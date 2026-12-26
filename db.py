import asyncio
import random
import time
from contextlib import asynccontextmanager

import aiosqlite

from config import COOLDOWN, DB_PATH, RARITIES

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
    id INTEGER PRIMARY KEY, name TEXT NOT NULL, coins INTEGER NOT NULL DEFAULT 0,
    last_drop INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS cards(
    id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, rarity INTEGER NOT NULL,
    path TEXT NOT NULL, file_id TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS inventory(
    user_id INTEGER NOT NULL REFERENCES users(id),
    card_id INTEGER NOT NULL REFERENCES cards(id),
    count INTEGER NOT NULL DEFAULT 1, PRIMARY KEY(user_id, card_id));
"""


class Database:
    def __init__(self, path=DB_PATH):
        self.path = path
        self.lock = asyncio.Lock()
        self.con: aiosqlite.Connection

    async def open(self):
        self.con = await aiosqlite.connect(self.path, isolation_level=None)
        self.con.row_factory = aiosqlite.Row
        await self.con.execute("PRAGMA journal_mode=WAL")
        await self.con.execute("PRAGMA foreign_keys=ON")
        await self.con.executescript(SCHEMA)

    async def close(self):
        await self.con.close()

    @asynccontextmanager
    async def tx(self):
        # Одно соединение на всех, поэтому транзакции идут строго по очереди
        async with self.lock:
            await self.con.execute("BEGIN IMMEDIATE")
            try:
                yield self.con
                await self.con.execute("COMMIT")
            except BaseException:
                await self.con.execute("ROLLBACK")
                raise

    async def all(self, sql, *args):
        async with self.lock:
            async with self.con.execute(sql, args) as cur:
                return await cur.fetchall()

    async def one(self, sql, *args):
        rows = await self.all(sql, *args)
        return rows[0] if rows else None

    async def touch_user(self, uid: int, name: str):
        async with self.tx() as con:
            await con.execute(
                "INSERT INTO users(id, name) VALUES(?, ?) "
                "ON CONFLICT(id) DO UPDATE SET name=excluded.name", (uid, name))

    async def drop(self, uid: int) -> dict:
        now = int(time.time())
        async with self.tx() as con:
            async with con.execute("SELECT last_drop FROM users WHERE id=?", (uid,)) as cur:
                last = (await cur.fetchone())["last_drop"]
            if now < last + COOLDOWN:
                return {"status": "wait", "ready": last + COOLDOWN}
            async with con.execute("SELECT * FROM cards WHERE active=1") as cur:
                cards = await cur.fetchall()
            if not cards:
                return {"status": "empty"}
            # Сначала редкость по весам (только непустые), потом карта внутри неё
            pool = sorted({c["rarity"] for c in cards})
            rid = random.choices(pool, [RARITIES[r].weight for r in pool])[0]
            card = random.choice([c for c in cards if c["rarity"] == rid])
            coins = random.randint(*RARITIES[rid].coins)
            await con.execute("UPDATE users SET last_drop=?, coins=coins+? WHERE id=?",
                              (now, coins, uid))
            async with con.execute(
                "INSERT INTO inventory(user_id, card_id) VALUES(?, ?) "
                "ON CONFLICT(user_id, card_id) DO UPDATE SET count=count+1 RETURNING count",
                    (uid, card["id"])) as cur:
                count = (await cur.fetchone())["count"]
            async with con.execute("SELECT coins FROM users WHERE id=?", (uid,)) as cur:
                balance = (await cur.fetchone())["coins"]
        return {"status": "ok", "card": card, "coins": coins, "count": count,
                "balance": balance, "ready": now + COOLDOWN, "previous": last}

    async def undo_drop(self, uid: int, result: dict):
        """Если сообщение с картой не отправилось, возвращаем всё назад."""
        cid = result["card"]["id"]
        async with self.tx() as con:
            await con.execute("UPDATE users SET last_drop=?, coins=coins-? WHERE id=?",
                              (result["previous"], result["coins"], uid))
            await con.execute("UPDATE inventory SET count=count-1 WHERE user_id=? AND card_id=?",
                              (uid, cid))
            await con.execute("DELETE FROM inventory WHERE count<=0")

    async def collection(self, uid: int, rarity: int = 0):
        return await self.all(
            "SELECT c.*, i.count FROM inventory i JOIN cards c ON c.id=i.card_id "
            "WHERE i.user_id=? AND (?=0 OR c.rarity=?) ORDER BY c.rarity DESC, c.name, c.id",
            uid, rarity, rarity)

    async def totals(self) -> dict[int, int]:
        rows = await self.all("SELECT rarity, COUNT(*) n FROM cards WHERE active=1 GROUP BY rarity")
        return {r["rarity"]: r["n"] for r in rows}

    async def ranking(self, mode: str):
        order = "coins DESC, uniq DESC" if mode == "coins" else "uniq DESC, total DESC, coins DESC"
        return await self.all(
            "SELECT u.id, u.name, u.coins, COUNT(i.card_id) uniq, COALESCE(SUM(i.count),0) total "
            "FROM users u LEFT JOIN inventory i ON i.user_id=u.id "
            f"GROUP BY u.id ORDER BY {order}, u.id")

    async def add_card(self, name, rarity, path, file_id) -> int:
        async with self.tx() as con:
            cur = await con.execute(
                "INSERT INTO cards(name, rarity, path, file_id) VALUES(?,?,?,?)",
                (name, rarity, path, file_id))
            return cur.lastrowid

    async def disable_card(self, cid: int) -> bool:
        async with self.tx() as con:
            cur = await con.execute("UPDATE cards SET active=0 WHERE id=? AND active=1", (cid,))
            return cur.rowcount > 0
