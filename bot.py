import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.types import BotCommand

import admin
import handlers
from config import BOT_TOKEN, CARDS_DIR
from db import Database


async def main():
    logging.basicConfig(level=logging.INFO)
    if not BOT_TOKEN:
        raise SystemExit("Задай BOT_TOKEN в .env")
    CARDS_DIR.mkdir(parents=True, exist_ok=True)
    db = Database()
    await db.open()
    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
    dp = Dispatcher(db=db)
    dp.include_routers(admin.router, handlers.router)
    commands = {"card": "🃏 Получить карту", "profile": "👤 Профиль",
                "collection": "📚 Коллекция", "top": "🏆 Топ", "help": "❓ Помощь"}
    await bot.set_my_commands([BotCommand(command=k, description=v) for k, v in commands.items()])
    try:
        await dp.start_polling(bot)
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
