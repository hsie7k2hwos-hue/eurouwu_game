"""Всё оформление: премиум-эмодзи, цветные кнопки и rich-сообщения."""
import json
from html import escape

from aiogram.types import (InlineKeyboardButton, InlineKeyboardMarkup, InputMediaPhoto,
                           InputRichMessage, InputRichMessageMedia, KeyboardButton,
                           ReplyKeyboardMarkup)

from config import EMOJI_PATH, RARITIES

DEFAULT_EMOJI = {r.key: r.dot for r in RARITIES.values()} | {
    "card": "🃏", "coin": "🪙", "profile": "👤", "collection": "📚", "top": "🏆", "gallery": "🎞"}

try:
    custom: dict[str, list[str]] = json.loads(EMOJI_PATH.read_text("utf-8"))
except (OSError, ValueError):
    custom = {}


def set_emoji(key: str, value: list[str] | None):
    if value:
        custom[key] = value  # [custom_emoji_id, обычный эмодзи-замена]
    else:
        custom.pop(key, None)
    EMOJI_PATH.write_text(json.dumps(custom, ensure_ascii=False, indent=2), "utf-8")


def em(key: str) -> str:
    if key in custom:
        eid, fallback = custom[key]
        return f'<tg-emoji emoji-id="{eid}">{fallback}</tg-emoji>'
    return DEFAULT_EMOJI[key]


def esc(text: str) -> str:
    return escape(text, quote=False)


def fmt(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def when(ts: int) -> str:
    # Telegram сам покажет «через 3 часа» в часовом поясе пользователя
    return f'<tg-time unix="{ts}" format="r">позже</tg-time>'


def btn(text, data, style=None, icon=None) -> InlineKeyboardButton:
    extra = {}
    if icon in custom:
        extra["icon_custom_emoji_id"] = custom[icon][0]
    elif icon:
        text = f"{DEFAULT_EMOJI[icon]} {text}"
    return InlineKeyboardButton(text=text, callback_data=data, style=style, **extra)


def kb(*rows) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[list(r) for r in rows])


MENU = {"card": "Получить карту", "profile": "Профиль",
        "collection": "Коллекция", "top": "Топ"}


def main_menu() -> ReplyKeyboardMarkup:
    def key(k, style=None):
        if k in custom:
            return KeyboardButton(text=MENU[k], style=style, icon_custom_emoji_id=custom[k][0])
        return KeyboardButton(text=f"{DEFAULT_EMOJI[k]} {MENU[k]}", style=style)
    return ReplyKeyboardMarkup(
        keyboard=[[key("card", "success")],
                  [key("profile", "primary"), key("collection", "primary")], [key("top")]],
        resize_keyboard=True, is_persistent=True)


def rich(html: str, cards=()) -> InputRichMessage:
    media = [InputRichMessageMedia(id=f"c{c['id']}", media=InputMediaPhoto(media=c["file_id"]))
             for c in cards]
    return InputRichMessage(html=html, media=media or None)


def img(card) -> str:
    return f'<img src="tg://photo?id=c{card["id"]}"/>'


def table(rows, header=None) -> str:
    out = "<table bordered striped>"
    if header:
        out += "<tr>" + "".join(f"<th>{h}</th>" for h in header) + "</tr>"
    for row in rows:
        out += "<tr>" + "".join(f"<td>{v}</td>" for v in row) + "</tr>"
    return out + "</table>"


def bar(have: int, total: int, width: int = 8) -> str:
    filled = round(width * have / total) if total else 0
    return "▰" * filled + "▱" * (width - filled)


def drop_view(uid: int, res: dict):
    card = res["card"]
    r = RARITIES[card["rarity"]]
    status = "✨ Новая!" if res["count"] == 1 else f"Повтор ×{res['count']}"
    html = (f"{img(card)}<h2>{em(r.key)} {esc(card['name'])}</h2>"
            + table([["Редкость", f"<b>{r.title}</b>"],
                     ["Награда", f"<b>+{fmt(res['coins'])}</b> {em('coin')}"],
                     ["Баланс", f"{fmt(res['balance'])} {em('coin')}"],
                     ["Статус", status]])
            + f"<footer>Следующая карта {when(res['ready'])}</footer>")
    markup = kb([btn("Коллекция", f"col:{uid}:0:0:new", "primary", "collection"),
                 btn("Профиль", f"pro:{uid}:new", icon="profile")])
    return rich(html, [card]), markup


def profile_view(uid, name, coins, cards, totals, ready, place_cards, place_coins):
    own = {rid: sum(1 for c in cards if c["rarity"] == rid and c["active"]) for rid in RARITIES}
    have, total = sum(own.values()), sum(totals.values())
    rows = [[f"{em(r.key)} {r.title}", bar(own[rid], totals.get(rid, 0)),
             f"{own[rid]}/{totals.get(rid, 0)}"] for rid, r in RARITIES.items()]
    html = (f"<h2>{em('profile')} {esc(name)}</h2>"
            + table([[f"{em('coin')} Монеты", f"<b>{fmt(coins)}</b>"],
                     [f"{em('card')} Всего получено", str(sum(c['count'] for c in cards))],
                     [f"{em('collection')} Собрано", f"{have}/{total}"],
                     [f"{em('top')} Место по картам", f"#{place_cards}"],
                     [f"{em('top')} Место по монетам", f"#{place_coins}"]])
            + "<h3>Прогресс коллекции</h3>" + table(rows)
            + "<footer>" + (f"Следующая карта {when(ready)}" if ready else "✅ Карта уже доступна!")
            + "</footer>")
    markup = kb([btn("Моя коллекция", f"col:{uid}:0:0", "primary", "collection")],
                [btn("Топ игроков", "top:cards:new", icon="top")])
    return rich(html), markup


def collection_view(uid: int, cards, rarity: int, idx: int):
    filters = [btn("• Все •" if rarity == 0 else "Все", f"col:{uid}:0:0",
                   "primary" if rarity == 0 else None)]
    for rid, r in RARITIES.items():
        filters.append(btn(f"[{r.dot}]" if rid == rarity else r.dot, f"col:{uid}:{rid}:0",
                           "primary" if rid == rarity else None))
    back = [btn("Профиль", f"pro:{uid}", icon="profile")]
    if not cards:
        title = RARITIES[rarity].title if rarity else "Коллекция"
        html = f"<h3>{em('collection')} {title}</h3><p>Здесь пока пусто. Напиши <code>карта</code>!</p>"
        return rich(html), kb(filters, back)

    idx %= len(cards)
    card, n = cards[idx], len(cards)
    r = RARITIES[card["rarity"]]
    dots = "".join("●" if i == idx * min(n, 10) // n else "○" for i in range(min(n, 10)))
    html = (f"{img(card)}<h3>{em(r.key)} {esc(card['name'])}</h3>"
            + table([["Редкость", r.title], ["Копий", f"×{card['count']}"],
                     ["Номер карты", f"#{card['id']}"]])
            + f"<footer>{dots}</footer>")
    nav = [btn("◀️", f"col:{uid}:{rarity}:{(idx - 1) % n}", "primary"),
           btn(f"{idx + 1} / {n}", "noop"),
           btn("▶️", f"col:{uid}:{rarity}:{(idx + 1) % n}", "primary")]
    back.insert(0, btn("Лента", f"gal:{uid}:{rarity}:{idx}", "success", "gallery"))
    return rich(html, [card]), kb(nav, filters, back)


def gallery_view(cards, idx: int):
    start = idx % len(cards) // 10 * 10
    page = cards[start:start + 10]
    items = "".join(f"<li>{em(RARITIES[c['rarity']].key)} {esc(c['name'])} ×{c['count']}</li>"
                    for c in page)
    photos = "".join(img(c) for c in page)
    if len(page) > 1:
        photos = f"<tg-slideshow>{photos}</tg-slideshow>"
    html = (f"<h3>{em('gallery')} Карты {start + 1}–{start + len(page)} из {len(cards)}</h3>"
            f"{photos}<details><summary>Список</summary><ul>{items}</ul></details>")
    return rich(html, page)


def top_view(rows, mode: str, viewer: int):
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    by_coins = mode == "coins"

    def line(place, u):
        name = esc(u["name"][:24])
        if u["id"] == viewer:
            name = f"<mark>{name}</mark>"
        return [medals.get(place, str(place)), name,
                fmt(u["coins"]) if by_coins else str(u["uniq"])]

    lines = [line(i, u) for i, u in enumerate(rows[:10], 1)]
    mine = next(((i, u) for i, u in enumerate(rows, 1) if u["id"] == viewer), None)
    if mine and mine[0] > 10:
        lines += [["…", "…", "…"], line(*mine)]
    title = "монетам" if by_coins else "картам"
    body = table(lines, ["№", "Игрок", em("coin") if by_coins else em("card")]) \
        if lines else "<p>Пока никого нет.</p>"
    html = f"<h2>{em('top')} Топ по {title}</h2>{body}"
    if not by_coins:
        html += "<footer>Считаются уникальные карты</footer>"
    markup = kb([btn("По картам", "top:cards", None if by_coins else "primary", "card"),
                 btn("По монетам", "top:coins", "primary" if by_coins else None, "coin")])
    return rich(html), markup


def help_view():
    chances = [[f"{em(r.key)} {r.title}", f"{r.weight:g}%", f"{r.coins[0]}–{r.coins[1]}"]
               for r in RARITIES.values()]
    html = (f"<h2>{em('card')} Карточный бот</h2><p>Собирай коллекцию и копи монеты.</p>"
            "<ul><li><code>карта</code> или /card: получить карту</li>"
            "<li><code>профиль</code> или /profile: твоя статистика</li>"
            "<li><code>коллекция</code> или /collection: слайдер карт</li>"
            "<li><code>топ</code> или /top: лучшие игроки</li></ul>"
            "<details><summary>Шансы и награды</summary>"
            + table(chances, ["Редкость", "Шанс", "Монеты"]) + "</details>")
    return rich(html)
