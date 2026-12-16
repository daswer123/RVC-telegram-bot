from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from parodist import __version__
from parodist.bot.context import AppContext
from parodist.bot.keyboards import main_menu_kb
from parodist.storage.db import UserSettings, VoiceReference
from parodist.storage.models_catalog import CharacterModel

router = Router(name="start")


def render_home_text(
    app: AppContext,
    s: UserSettings,
    char: CharacterModel | None,
    ref: VoiceReference | None = None,
) -> str:
    is_seed = app.vc.seed_vc_enabled and s.engine == "seed_vc"
    mode_line = "🎵 AI-кавер (вокал + минус)" if s.cover_mode else "🎙 Конвертация голоса"
    fx_line = "включены" if s.effects.any_enabled() else "выключены"

    if is_seed:
        ref_line = f"<b>{ref.name}</b> ({ref.duration_sec:.0f}с)" if ref else "<i>не выбран</i>"
        engine_block = (
            f"• Движок: <b>✨ Seed-VC (Zero-Shot, {app.settings.seed_vc_model})</b>\n"
            f"• Референс: {ref_line}\n"
            f"• Seed-VC: <code>{s.seed_diffusion_steps} шагов</code> · "
            f"auto-F0 <code>{'вкл' if s.seed_auto_f0_adjust else 'выкл'}</code> · "
            f"тон <code>{s.seed_semi_tone_shift:+d}</code> · CFG <code>{s.seed_cfg_rate:.2f}</code>\n"
        )
    else:
        char_line = f"<b>{char.name}</b> ({char.category})" if char else "<i>не выбран</i>"
        engine_block = (
            f"• Движок: <b>🧠 RVC (.pth модели)</b>\n"
            f"• Голос: {char_line}\n"
            f"• RVC: <code>{s.f0_method}</code> · pitch <code>{s.pitch:+d}</code> · index <code>{s.index_rate:.2f}</code>\n"
            f"• RVC моделей в каталоге: <b>{app.catalog.total_count}</b>\n"
        )

    return (
        f"🎭 <b>Mr. Parodist v{__version__}</b> — локальный RVC + Seed-VC бот\n\n"
        f"{engine_block}"
        f"• Режим: {mode_line}\n"
        f"• Эффекты: {fx_line} · Silero: <code>{s.silero_speaker}</code>\n\n"
        "Просто отправь <b>голосовое</b>, <b>аудио</b>, <b>видео</b>, <b>кружок</b> "
        "или <b>ссылку на YouTube</b> — я всё обработаю локально."
    )


async def _ensure_selections(
    app: AppContext, user_id: int
) -> tuple[UserSettings, CharacterModel | None, VoiceReference | None]:
    s = await app.db.get_settings(user_id)
    dirty = False

    if s.engine == "seed_vc" and not app.vc.seed_vc_enabled:
        s.engine = "rvc"
        dirty = True

    char = app.catalog.get(s.character_id)
    if char is None:
        char = app.catalog.first()
        if char is not None:
            s.character_id = char.id
            dirty = True

    ref = await app.db.get_reference(user_id, s.reference_id)
    if ref is None:
        refs = await app.db.list_references(user_id)
        if refs:
            ref = refs[0]
            s.reference_id = ref.id
            dirty = True

    if dirty:
        await app.db.save_settings(user_id, s)
    return s, char, ref


@router.message(CommandStart())
@router.message(Command("menu"))
async def cmd_start(message: Message, state: FSMContext, app: AppContext) -> None:
    await state.clear()
    assert message.from_user is not None
    s, char, ref = await _ensure_selections(app, message.from_user.id)
    await message.answer(
        render_home_text(app, s, char, ref),
        reply_markup=main_menu_kb(s, char, ref, seed_vc_enabled=app.vc.seed_vc_enabled),
    )


@router.message(Command("help"))
async def cmd_help(message: Message) -> None:
    await message.answer(
        "📖 <b>Как пользоваться Mr. Parodist v2.0</b>\n\n"
        "<b>Два локальных движка на выбор:</b>\n"
        "• <b>🧠 RVC</b> — классическая конвертация по обученным <code>.pth</code>-моделям из папки <code>MODELS/</code>.\n"
        "• <b>✨ Seed-VC (Zero-Shot 44.1 кГц)</b> — перенос любого голоса по короткому 5–20 сек референсу без обучения! "
        "Особенно хорош для <b>пения и AI-каверов</b>.\n\n"
        "<b>Как начать:</b>\n"
        "1. В /menu выбери движок и голос (RVC-персонажа или свой голосовой референс для Seed-VC).\n"
        "2. Отправь голосовое, аудио, видео или кружок.\n"
        "3. Включи <b>AI-кавер</b> или скинь ссылку на YouTube — бот отделит вокал (UVR5), "
        "перенесёт его и сведёт обратно с минусом.\n"
        "4. Используй <b>Озвучить текст</b> для Silero TTS v5.6 → RVC / Seed-VC.\n\n"
        "<b>Команды:</b> /menu · /separate · /reload · /status · /reset"
    )


@router.message(Command("reset"))
async def cmd_reset(message: Message, state: FSMContext, app: AppContext) -> None:
    await state.clear()
    assert message.from_user is not None
    await app.db.reset_settings(message.from_user.id)
    s, char, ref = await _ensure_selections(app, message.from_user.id)
    await message.answer(
        "♻️ Настройки сброшены к стандартным.\n\n" + render_home_text(app, s, char, ref),
        reply_markup=main_menu_kb(s, char, ref, seed_vc_enabled=app.vc.seed_vc_enabled),
    )


@router.message(Command("status"))
async def cmd_status(message: Message, app: AppContext) -> None:
    active = app.vc.active_engine or "idle (не загружен)"
    seed_state = f"вкл ({app.settings.seed_vc_model})" if app.vc.seed_vc_enabled else "выкл"
    await message.answer(
        f"🖥 <b>Статус Mr. Parodist v{__version__}</b>\n\n"
        f"• Устройство: <code>{app.resolved_device}</code> (FP16: <code>{app.resolved_is_half}</code>)\n"
        f"• Активный движок в VRAM: <code>{active}</code>\n"
        f"• Seed-VC: <code>{seed_state}</code>\n"
        f"• RVC моделей в каталоге: <b>{app.catalog.total_count}</b>\n"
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
    await message.answer(f"🔄 Каталог RVC моделей обновлён. Найдено голосов: <b>{count}</b>.")


@router.callback_query(F.data == "sys:reload")
async def cb_reload(cb: CallbackQuery, app: AppContext) -> None:
    admins = app.settings.admin_user_ids
    if admins and cb.from_user.id not in admins:
        await cb.answer("⛔ Только для администраторов.", show_alert=True)
        return
    count = app.catalog.reload()
    s, char, ref = await _ensure_selections(app, cb.from_user.id)
    await cb.answer(f"Обновлено! Найдено моделей: {count}")
    if cb.message:
        await cb.message.edit_text(
            render_home_text(app, s, char, ref),
            reply_markup=main_menu_kb(s, char, ref, seed_vc_enabled=app.vc.seed_vc_enabled),
        )


@router.callback_query(F.data == "menu:home")
async def cb_home(cb: CallbackQuery, state: FSMContext, app: AppContext) -> None:
    await state.clear()
    s, char, ref = await _ensure_selections(app, cb.from_user.id)
    await cb.answer()
    if cb.message:
        try:
            await cb.message.edit_text(
                render_home_text(app, s, char, ref),
                reply_markup=main_menu_kb(s, char, ref, seed_vc_enabled=app.vc.seed_vc_enabled),
            )
        except Exception:
            await cb.message.answer(
                render_home_text(app, s, char, ref),
                reply_markup=main_menu_kb(s, char, ref, seed_vc_enabled=app.vc.seed_vc_enabled),
            )


@router.callback_query(F.data == "noop")
async def cb_noop(cb: CallbackQuery) -> None:
    await cb.answer()
