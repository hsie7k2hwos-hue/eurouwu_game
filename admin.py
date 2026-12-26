import uuid
from pathlib import Path

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, FSInputFile, Message

import ui
from config import ADMIN_IDS, CARDS_DIR, RARITIES
from db import Database

router = Router()
router.message.filter(F.chat.type == "private", F.from_user.id.in_(ADMIN_IDS))
router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))

EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


class AddCard(StatesGroup):
    image = State()
    name = State()
    rarity = State()


@router.message(Command("admin"))
async def panel(message: Message):
    await message.answer(
        "🛠 <b>Админ-панель</b>\n"
        "/addcard: добавить карту\n/cards: список карт\n"
        "/delcard ID: убрать карту из выпадения\n/cancel: отмена\n"
        "/setemoji КЛЮЧ ✨: назначить премиум-эмодзи (off вместо эмодзи сбрасывает)\n"
        f"Ключи: <code>{' '.join(ui.DEFAULT_EMOJI)}</code>")


@router.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext):
    await cancel_silent(state)
    await message.answer("Отменено.")


@router.message(Command("addcard"))
async def add_start(message: Message, state: FSMContext):
    await cancel_silent(state)
    await state.set_state(AddCard.image)
    await message.answer("🖼 Пришли изображение.\nЧтобы сохранить оригинал без сжатия, "
                         "отправь его <b>файлом</b>.")


async def cancel_silent(state: FSMContext):
    if path := (await state.get_data()).get("path"):
        Path(path).unlink(missing_ok=True)
    await state.clear()


@router.message(AddCard.image, F.photo | F.document)
async def add_image(message: Message, state: FSMContext):
    if message.photo:
        source, ext = message.photo[-1], ".jpg"
    else:
        source = message.document
        ext = Path(source.file_name or "").suffix.lower()
        if ext not in EXTENSIONS:
            return await message.answer("Нужен JPG, PNG или WEBP.")
    # Лимит Telegram для отправки фото ботом: 10 МБ
    if (source.file_size or 0) > 10 * 1024 * 1024:
        return await message.answer("Файл больше 10 МБ, пришли поменьше.")

    path = CARDS_DIR / f"{uuid.uuid4().hex}{ext}"
    await message.bot.download(source, destination=path)
    try:
        # Превью заодно даёт file_id именно типа «фото»
        preview = await message.answer_photo(FSInputFile(path), caption="Так будет выглядеть карта")
    except TelegramAPIError as e:
        path.unlink(missing_ok=True)
        return await message.answer(f"Telegram не принял картинку: {ui.esc(str(e))}")
    await state.update_data(path=str(path), file_id=preview.photo[-1].file_id)
    await state.set_state(AddCard.name)
    await message.answer("✏️ Название карты (до 64 символов):")


@router.message(AddCard.name, F.text, ~F.text.startswith("/"))
async def add_name(message: Message, state: FSMContext):
    name = message.text.strip()
    if not 1 <= len(name) <= 64:
        return await message.answer("Нужно от 1 до 64 символов.")
    await state.update_data(name=name)
    await state.set_state(AddCard.rarity)
    styles = {5: "success", 4: "primary", 3: "danger", 2: "primary", 1: None}
    rows = [[ui.btn(r.title, f"rar:{rid}", styles[rid], r.key)] for rid, r in RARITIES.items()]
    await message.answer("💎 Выбери редкость:", reply_markup=ui.kb(*rows))


@router.callback_query(AddCard.rarity, F.data.startswith("rar:"))
async def add_rarity(query: CallbackQuery, state: FSMContext, db: Database):
    rid = int(query.data.split(":")[1])
    data = await state.get_data()
    await state.clear()  # до записи, чтобы двойной клик не создал дубль
    cid = await db.add_card(data["name"], rid, data["path"], data["file_id"])
    await query.answer("Сохранено ✅")
    await query.message.edit_text(
        f"✅ Карта <b>#{cid} {ui.esc(data['name'])}</b> ({RARITIES[rid].title}) добавлена.\n"
        "Ещё одну: /addcard")


@router.message(Command("cards"))
async def cards_list(message: Message, db: Database):
    rows = await db.all("SELECT * FROM cards WHERE active=1 ORDER BY rarity DESC, id")
    if not rows:
        return await message.answer("Карт пока нет: /addcard")
    for i in range(0, len(rows), 50):
        body = [[str(c["id"]), ui.esc(c["name"]), f"{ui.em(RARITIES[c['rarity']].key)} "
                 f"{RARITIES[c['rarity']].title}"] for c in rows[i:i + 50]]
        await message.bot.send_rich_message(
            chat_id=message.chat.id, rich_message=ui.rich(ui.table(body, ["ID", "Название", "Редкость"])))


@router.message(Command("delcard"))
async def delete(message: Message, command: CommandObject, db: Database):
    if not (command.args or "").isdigit():
        return await message.answer("Формат: <code>/delcard 12</code>")
    ok = await db.disable_card(int(command.args))
    await message.answer("🗑 Больше не выпадает. У владельцев карта осталась."
                         if ok else "Карта не найдена.")


@router.message(Command("setemoji"))
async def setemoji(message: Message, command: CommandObject):
    args = (command.args or "").split()
    if len(args) != 2 or args[0] not in ui.DEFAULT_EMOJI:
        return await message.answer("Формат: <code>/setemoji legendary ✨</code>. Ключи: /admin")
    if args[1] == "off":
        ui.set_emoji(args[0], None)
        return await message.answer("Сброшено.", reply_markup=ui.main_menu())
    entity = next((e for e in message.entities or [] if e.type == "custom_emoji"), None)
    if not entity:
        return await message.answer("Это обычный эмодзи. Нужен премиум (кастомный).")
    ui.set_emoji(args[0], [entity.custom_emoji_id, entity.extract_from(message.text)])
    try:
        await message.answer(f"Готово: {ui.em(args[0])}", reply_markup=ui.main_menu())
    except TelegramAPIError as e:
        ui.set_emoji(args[0], None)
        await message.answer(f"Telegram не разрешил этот эмодзи: {ui.esc(str(e))}")
