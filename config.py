import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_IDS = {int(x) for x in os.getenv("ADMIN_IDS", "").replace(" ", "").split(",") if x}
DATA_DIR = Path(os.getenv("DATA_DIR", "data"))
CARDS_DIR = DATA_DIR / "cards"
DB_PATH = DATA_DIR / "bot.db"
EMOJI_PATH = DATA_DIR / "emoji.json"
COOLDOWN = int(float(os.getenv("COOLDOWN_HOURS", "4")) * 3600)


@dataclass(frozen=True)
class Rarity:
    id: int
    key: str
    title: str
    dot: str
    weight: float           # вес выпадения (сумма = 100 → это проценты)
    coins: tuple[int, int]  # награда от и до


RARITIES = {r.id: r for r in (
    Rarity(5, "legendary", "Легендарная", "🟡", 2, (500, 800)),
    Rarity(4, "epic", "Эпическая", "🟣", 6, (200, 300)),
    Rarity(3, "super", "Сверхредкая", "🔴", 12, (100, 150)),
    Rarity(2, "rare", "Редкая", "🔵", 25, (50, 75)),
    Rarity(1, "common", "Обычная", "⚪️", 55, (15, 30)),
)}
