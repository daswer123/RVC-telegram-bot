from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from parodist import __version__
from parodist.bot.context import AppContext
from parodist.bot.keyboards import main_menu_kb
from parodist.storage.db import UserSettings
from parodist.storage.models_catalog import CharacterModel

router = Router(name="start")


def render_home_text(
    app: AppContext, s: UserSettings, char: CharacterModel | None
) -> str:
    char_line = f"<b>{char.name}</b> ({char.category})" if char else "<i>не выбран</i>"
    mode_line = "🎵 AI-кавер (вокал + минус)" if s.cover_mode else "🎙 Конвертация голоса"
    fx_line = "включены" if s.effects.any_enabled() else "выключены"
    return (
        f"🎭 <b>Mr. Parodist v{__version__}</b> — локальный RVC-бот\n\n"
        f"• Голос: {char_line}\n"
        f"• Режим: {mode_line}\n"
        f"• RVC: <code>{s.f0_method}</code> · pitch <code>{s.pitch:+d}</code> · index <code>{s.index_rate:.2f}</code>\n"
        f"• Эффекты: {fx_line} · Silero: <code>{s.silero_speaker}</code>\n"
        f"• Моделей в каталоге: <b>{app.catalog.total_count}</b>\n\n"
        "Просто отправь <b>голосовое</b>, <b>аудио</b>, <b>видео</b>, <b>кружок</b> "
        "или <b>ссылку на YouTube</b> — я всё обработаю локально."
    )


async def _ensure_character(app: AppContext, user_id: int) -> tuple[UserSettings, CharacterModel | None]:
    s = await app.db.get_settings(user_id)
    char = app.catalog.get(s.character_id)
    if char is None:
        char = app.catalog.first()
        if char is not None:
            s.character_id = char.id
            await app.db.save_settings(user_id, s)
    return s, char


@router.message(CommandStart())
@router.message(Command("menu"))
async def cmd_start(message: Message, state: FSMContext, app: AppContext) -> None:
    await state.clear()
    assert message.from_user is not None
    s, char = await _ensure_character(app, message.from_user.id)
    await message.answer(
        render_home_text(app, s, char),
        reply_markup=main_menu_kb(s, char),
    )


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(
        "📖 <b>Как пользоваться Mr. Parodist v2.0</b>\n\n"
        "1. Выбери голос персонажа в /menu (или найди через поиск).\n"
        "2. Отправь голосовое, аудио, видео или кружок — бот перенесёт голос через RVC.\n"
        "3. Включи режим <b>AI-кавер</b> и скинь песню или ссылку на YouTube — бот отделит вокал, "
        "заменит его на выбранного персонажа и сведёт обратно с минусом.\n"
        "4. Используй <b>Озвучить текст</b> для локального Silero TTS v5.6 + RVC.\n\n"
        "<b>Команды:</b>\n"
        "/menu — главное меню\n"
        "/separate — разделить трек на вокал и инструментал\n"
        "/reload — пересканировать папку MODELS без перезапуска\n"
        "/reset — сбросить все настройки к значениям по умолчанию\n"
        "/status — состояние очереди и устройства"
    )


@router.message(Command("reset"))
async def cmd_reset(message: Message, state: FSMContext, app: AppContext) -> None:
    await state.clear()
    assert message.from_user is not None
    await app.db.reset_settings(message.from_user.id)
    s, char = await _ensure_character(app, message.from_user.id)
    await message.answer(
        "♻️ Настройки сброшены к стандартным.\n\n" + render_home_text(app, s, char),
        reply_markup=main_menu_kb(s, char),
    )


@router.message(Command("status"))
async def cmd_status(message: Message, app: AppContext) -> None:
    await message.answer(
        f"🖥 <b>Статус Mr. Parodist v{__version__}</b>\n\n"
        f"• Устройство: <code>{app.resolved_device}</code> (FP16: <code>{app.resolved_is_half}</code>)\n"
        f"• Моделей загружено: <b>{app.catalog.total_count}</b>\n"
        f"• Активных задач: <b>{app.queue.active_jobs}</b> / {app.settings.max_concurrent_jobs}\n"
        f"• В очереди: <b>{app.queue.waiting_jobs}</b>"
    )


@router.message(Command("reload"))
async def cmd_reload(message: Message, app: AppContext) -> None:
    assert message.from_user is not None
    admins = app.settings.admin_user_ids
    if admins and message.from_user.id not in admins:
        await message.answer("⛔ Команда /reload доступна только администраторам.")
        return
    count = app.catalog.reload()
    await message.answer(f"🔄 Каталог моделей обновлён. Найдено голосов: <b>{count}</b>.")


@router.callback_query(F.data == "sys:reload")
async def cb_reload(cb: CallbackQuery, app: AppContext) -> None:
    admins = app.settings.admin_user_ids
    if admins and cb.from_user.id not in admins:
        await cb.answer("⛔ Только для администраторов.", show_alert=True)
        return
    count = app.catalog.reload()
    s, char = await _ensure_character(app, cb.from_user.id)
    await cb.answer(f"Обновлено! Найдено моделей: {count}")
    if cb.message:
        await cb.message.edit_text(
            render_home_text(app, s, char),
            reply_markup=main_menu_kb(s, char),
        )


@router.callback_query(F.data == "menu:home")
async def cb_home(cb: CallbackQuery, state: FSMContext, app: AppContext) -> None:
    await state.clear()
    s, char = await _ensure_character(app, cb.from_user.id)
    await cb.answer()
    if cb.message:
        try:
            await cb.message.edit_text(
                render_home_text(app, s, char),
                reply_markup=main_menu_kb(s, char),
            )
        except Exception:
            await cb.message.answer(
                render_home_text(app, s, char),
                reply_markup=main_menu_kb(s, char),
            )


@router.callback_query(F.data == "noop")
async def cb_noop(cb: CallbackQuery) -> None:
    await cb.answer()
