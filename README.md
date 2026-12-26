# Карточный бот (aiogram 3 + aiosqlite)

## Запуск (Python 3.10+)
    python -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    cp .env.example .env   # впиши BOT_TOKEN и ADMIN_IDS
    python bot.py

## Настройка
1. **Группы:** в @BotFather отключи Group Privacy (`/setprivacy` → Disable), затем
   заново добавь бота в группу. Иначе он не увидит слово «карта».
2. **Карты:** в ЛС боту `/addcard` (от админа). Оригиналы лежат в `data/cards/`.
3. **Премиум-эмодзи:** `/setemoji legendary <премиум-эмодзи>`. Нужен Telegram Premium
   у владельца бота (или купленный на Fragment юзернейм бота).

Шансы и награды меняются в `config.py`. Для бэкапа копируй папку `data` при остановленном боте.
file_id привязаны к боту: при переезде на другого бота карты нужно загрузить заново.
