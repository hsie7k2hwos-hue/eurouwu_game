import logging
import time
from contextlib import suppress

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, CommandStart, or_f
from aiogram.types import CallbackQuery, Message, ReplyParameters, User

import ui
from config import COOLDOWN, RARITIES
from db import Database

router = Router()
log = logging.getLogger(__name__)


def trigger(command: str, word: str):
    """Команда, слово в любом чате или кнопка меню в ЛС."""
    label = ui.MENU[command]
    texts = F.text.lower().strip().in_({word})
    button = (F.chat.type == "private") & F.text.in_({label, f"{ui.DEFAULT_EMOJI[command]} {label}"})
    return or_f(Command(command), texts, button)


async def send(bot: Bot, chat_id: int, content, markup=None, reply_to=None, thread=None):
    return await bot.send_rich_message(
        chat_id=chat_id, rich_message=content, reply_markup=markup, message_thread_id=thread,
        reply_parameters=ReplyParameters(message_id=reply_to, allow_sending_without_reply=True)
        if reply_to else None)


async def answer(message: Message, content, markup=None):
    thread = message.message_thread_id if message.is_topic_message else None
    return await send(message.bot, message.chat.id, content, markup, message.message_id, thread)


async def register(db: Database, message: Message) -> User | None:
    user = message.from_user
    if message.sender_chat or not user or user.is_bot:
        await message.reply("Отключи анонимность или отправь сообщение от своего имени 🙂")
        return None
    await db.touch_user(user.id, user.full_name)
    return user


@router.message(CommandStart())
async def start(message: Message, db: Database):
    if not await register(db, message):
        return
    if message.chat.type == "private":
        await message.answer("👋 Меню внизу экрана.", reply_markup=ui.main_menu())
    await answer(message, ui.help_view())


@router.message(Command("help"))
async def help_(message: Message):
    await answer(message, ui.help_view())


@router.message(trigger("card", "карта"))
async def get_card(message: Message, db: Database):
    if not (user := await register(db, message)):
        return
    res = await db.drop(user.id)
    if res["status"] == "empty":
        await message.reply("😔 Админы ещё не добавили ни одной карты.")
    elif res["status"] == "wait":
        await message.reply(f"⏳ <b>{ui.esc(user.first_name)}</b>, следующая карта "
                            f"{ui.when(res['ready'])}.")
    else:
        try:
            await answer(message, *ui.drop_view(user.id, res))
        except TelegramAPIError:
            await db.undo_drop(user.id, res)
            log.exception("Не удалось отправить карту, откат")
            with suppress(TelegramAPIError):
                await message.reply("⚠️ Не получилось отправить карту. Кулдаун не потрачен.")


async def profile_data(db: Database, uid: int):
    user = await db.one("SELECT * FROM users WHERE id=?", uid)
    ready = user["last_drop"] + COOLDOWN
    places = []
    for mode in ("cards", "coins"):
        rows = await db.ranking(mode)
        places.append(next(i for i, r in enumerate(rows, 1) if r["id"] == uid))
    return ui.profile_view(uid, user["name"], user["coins"], await db.collection(uid),
                           await db.totals(), ready if ready > time.time() else 0, *places)


@router.message(trigger("profile", "профиль"))
async def profile(message: Message, db: Database):
    if user := await register(db, message):
        await answer(message, *await profile_data(db, user.id))


@router.message(trigger("collection", "коллекция"))
async def collection(message: Message, db: Database):
    if user := await register(db, message):
        cards = await db.collection(user.id)
        await answer(message, *ui.collection_view(user.id, cards, 0, 0))


@router.message(trigger("top", "топ"))
async def top(message: Message, db: Database):
    if user := await register(db, message):
        await answer(message, *ui.top_view(await db.ranking("cards"), "cards", user.id))


async def show(query: CallbackQuery, content, markup, new: bool):
    """Листаем на месте; из сообщения с выпавшей картой открываем новое."""
    msg = query.message
    if new:
        thread = msg.message_thread_id if getattr(msg, "is_topic_message", False) else None
        await send(query.bot, msg.chat.id, content, markup, msg.message_id, thread)
        return
    try:
        await query.bot.edit_message_text(chat_id=msg.chat.id, message_id=msg.message_id,
                                          rich_message=content, reply_markup=markup)
    except TelegramBadRequest as e:
        if "not modified" not in str(e):
            raise


def foreign(query: CallbackQuery, uid: str) -> bool:
    return query.from_user.id != int(uid)


ALIEN = "Это чужое меню. Напиши «профиль», чтобы открыть своё."


@router.callback_query(F.data.startswith("col:"))
async def on_collection(query: CallbackQuery, db: Database):
    _, uid, rarity, idx, *new = query.data.split(":")
    if foreign(query, uid):
        return await query.answer(ALIEN, show_alert=True)
    await query.answer()
    cards = await db.collection(int(uid), int(rarity))
    await show(query, *ui.collection_view(int(uid), cards, int(rarity), int(idx)), bool(new))


@router.callback_query(F.data.startswith("gal:"))
async def on_gallery(query: CallbackQuery, db: Database):
    _, uid, rarity, idx = query.data.split(":")
    if foreign(query, uid):
        return await query.answer(ALIEN, show_alert=True)
    await query.answer()
    if cards := await db.collection(int(uid), int(rarity)):
        await show(query, ui.gallery_view(cards, int(idx)), None, True)


@router.callback_query(F.data.startswith("pro:"))
async def on_profile(query: CallbackQuery, db: Database):
    _, uid, *new = query.data.split(":")
    if foreign(query, uid):
        return await query.answer(ALIEN, show_alert=True)
    await query.answer()
    await show(query, *await profile_data(db, int(uid)), bool(new))


@router.callback_query(F.data.startswith("top:"))
async def on_top(query: CallbackQuery, db: Database):
    _, mode, *new = query.data.split(":")
    await query.answer()
    await db.touch_user(query.from_user.id, query.from_user.full_name)
    rows = await db.ranking(mode)
    await show(query, *ui.top_view(rows, mode, query.from_user.id), bool(new))


@router.callback_query(F.data == "noop")
async def noop(query: CallbackQuery):
    await query.answer()
