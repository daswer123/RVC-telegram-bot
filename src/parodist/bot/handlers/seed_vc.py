from __future__ import annotations

import logging
import shutil
import tempfile
import uuid
from pathlib import Path

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from parodist.bot.context import AppContext
from parodist.bot.keyboards import main_menu_kb, references_kb, seed_vc_settings_kb
from parodist.bot.states import BotStates
from parodist.engines import audio_tools
from parodist.storage.db import UserSettings

logger = logging.getLogger(__name__)
router = Router(name="seed_vc")


def render_seed_settings_text(s: UserSettings, preset_name: str) -> str:
    return (
        "✨ <b>Настройки Seed-VC (Zero-Shot)</b>\n\n"
        f"• <b>Модель:</b> <code>{preset_name}</code> (44.1 кГц BigVGAN — идеален для пения и каверов)\n"
        f"• <b>Шаги диффузии:</b> <code>{s.seed_diffusion_steps}</code> (15 быстро · 30 баланс · 50 студия)\n"
        f"• <b>Авто-питч (F0):</b> <b>{'ВКЛ' if s.seed_auto_f0_adjust else 'ВЫКЛ'}</b> (подгоняет высоту под референс)\n"
        f"• <b>Сдвиг тона:</b> <code>{s.seed_semi_tone_shift:+d}</code> полутонов\n"
        f"• <b>CFG Rate:</b> <code>{s.seed_cfg_rate:.2f}</code> (сила похожести на референс, обычно 0.7)\n"
        f"• <b>Формат ответа:</b> {'голосовое (OGG)' if s.output_format == 'voice' else 'аудио (MP3)'}"
    )


@router.callback_query(F.data == "seed:toggle_engine")
async def cb_toggle_engine(cb: CallbackQuery, app: AppContext) -> None:
    if not app.vc.seed_vc_enabled:
        await cb.answer("Seed-VC отключён в .env (ENABLE_SEED_VC=false).", show_alert=True)
        return

    from parodist.bot.handlers.start import render_home_text

    user_id = cb.from_user.id
    s = await app.db.get_settings(user_id)
    s.engine = "seed_vc" if s.engine != "seed_vc" else "rvc"
    await app.db.save_settings(user_id, s)

    char = app.catalog.get(s.character_id) or app.catalog.first()
    ref = await app.db.get_reference(user_id, s.reference_id)
    if ref is None:
        refs = await app.db.list_references(user_id)
        if refs:
            ref = refs[0]
            s.reference_id = ref.id
            await app.db.save_settings(user_id, s)

    label = "Seed-VC (Zero-Shot)" if s.engine == "seed_vc" else "RVC (.pth)"
    await cb.answer(f"Движок переключён: {label}")
    if cb.message:
        await cb.message.edit_text(
            render_home_text(app, s, char, ref),
            reply_markup=main_menu_kb(s, char, ref, seed_vc_enabled=app.vc.seed_vc_enabled),
        )


@router.callback_query(F.data == "seed:refs")
async def cb_refs_list(cb: CallbackQuery, app: AppContext) -> None:
    user_id = cb.from_user.id
    s = await app.db.get_settings(user_id)
    refs = await app.db.list_references(user_id)
    await cb.answer()
    if cb.message:
        text = (
            "🎙 <b>Мои голосовые референсы (Seed-VC)</b>\n\n"
            "Загрузи чистую запись голоса длительностью <b>5–20 секунд</b> (без музыки и шума) — "
            "Seed-VC мгновенно перенесёт этот тембр в любое голосовое, текст или AI-кавер без обучения."
        )
        if not refs:
            text += "\n\n<i>У тебя пока нет ни одного референса. Нажми «➕ Загрузить новый референс».</i>"
        await cb.message.edit_text(text, reply_markup=references_kb(refs, s.reference_id))


@router.callback_query(F.data == "seed:ref_add")
async def cb_ref_add(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(BotStates.waiting_ref_audio)
    await cb.answer()
    if cb.message:
        await cb.message.answer(
            "🎙 Отправь <b>голосовое сообщение</b> или <b>аудиофайл</b> (оптимально 5–20 секунд чистого голоса), "
            "который станет референсом для Seed-VC."
        )


@router.message(BotStates.waiting_ref_audio)
async def msg_ref_audio(message: Message, state: FSMContext, app: AppContext) -> None:
    assert message.bot is not None and message.from_user is not None
    file_id = None
    ext = ".ogg"
    if message.voice:
        file_id, ext = message.voice.file_id, ".ogg"
    elif message.audio:
        file_id = message.audio.file_id
        ext = Path(message.audio.file_name or "ref.mp3").suffix or ".mp3"
    elif message.document:
        file_id = message.document.file_id
        ext = Path(message.document.file_name or "ref.wav").suffix or ".wav"

    if not file_id:
        await message.answer("Отправь голосовое или аудиофайл (или /menu для отмены).")
        return

    tmp_dir = Path(tempfile.mkdtemp(prefix="ref_", dir=app.settings.temp_dir))
    try:
        tg_file = await message.bot.get_file(file_id)
        raw_path = tmp_dir / f"raw{ext}"
        await message.bot.download_file(tg_file.file_path, destination=raw_path)

        dur = await audio_tools.probe_duration(raw_path)
        if dur < 1.5:
            shutil.rmtree(tmp_dir, ignore_errors=True)
            await message.answer("⚠️ Запись слишком короткая (меньше 1.5 сек). Отправь 5–20 секунд речи или пения.")
            return

        # Convert to clean 44.1 kHz mono WAV (Seed-VC singing native rate)
        user_ref_dir = app.settings.references_dir / str(message.from_user.id)
        user_ref_dir.mkdir(parents=True, exist_ok=True)
        final_wav = user_ref_dir / f"{uuid.uuid4().hex[:12]}.wav"
        await audio_tools.to_wav(raw_path, final_wav, sample_rate=44100, mono=True)
        shutil.rmtree(tmp_dir, ignore_errors=True)

        await state.set_state(BotStates.waiting_ref_name)
        await state.update_data(ref_path=str(final_wav), ref_duration=min(dur, 25.0))
        note = " (Seed-VC использует первые 25 сек)" if dur > 25.0 else ""
        await message.answer(
            f"✅ Аудио принято ({dur:.1f} сек{note}).\n"
            "Теперь введи <b>название</b> для этого референса (например: <code>Мой голос</code> или <code>Фредди</code>):"
        )
    except Exception as exc:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        logger.exception("Failed to process reference audio")
        await message.answer(f"❌ Не удалось обработать файл: <code>{exc}</code>")


@router.message(BotStates.waiting_ref_name, F.text)
async def msg_ref_name(message: Message, state: FSMContext, app: AppContext) -> None:
    assert message.from_user is not None
    name = (message.text or "").strip()[:40]
    if not name:
        await message.answer("Название не может быть пустым.")
        return

    data = await state.get_data()
    ref_path = Path(data["ref_path"])
    ref_dur = float(data.get("ref_duration", 0.0))
    await state.clear()

    user_id = message.from_user.id
    ref = await app.db.add_reference(user_id, name, ref_path, ref_dur)

    # Auto-select new reference & switch engine to seed_vc
    s = await app.db.get_settings(user_id)
    s.reference_id = ref.id
    s.engine = "seed_vc"
    await app.db.save_settings(user_id, s)

    refs = await app.db.list_references(user_id)
    await message.answer(
        f"✅ Референс «<b>{ref.name}</b>» сохранён и выбран!\n"
        "Движок переключён на <b>Seed-VC</b>. Просто отправь голосовое, песню или ссылку на YouTube.",
        reply_markup=references_kb(refs, s.reference_id),
    )


@router.callback_query(F.data.startswith("seed:ref_pick:"))
async def cb_ref_pick(cb: CallbackQuery, app: AppContext) -> None:
    ref_id = int(cb.data.split(":")[2])
    user_id = cb.from_user.id
    ref = await app.db.get_reference(user_id, ref_id)
    if ref is None:
        await cb.answer("Референс не найден.", show_alert=True)
        return
    s = await app.db.get_settings(user_id)
    s.reference_id = ref.id
    s.engine = "seed_vc"
    await app.db.save_settings(user_id, s)
    refs = await app.db.list_references(user_id)
    await cb.answer(f"Выбран референс: {ref.name}")
    if cb.message:
        await cb.message.edit_reply_markup(reply_markup=references_kb(refs, s.reference_id))


@router.callback_query(F.data.startswith("seed:ref_del:"))
async def cb_ref_del(cb: CallbackQuery, app: AppContext) -> None:
    ref_id = int(cb.data.split(":")[2])
    user_id = cb.from_user.id
    deleted_path = await app.db.delete_reference(user_id, ref_id)
    if deleted_path and deleted_path.is_file():
        try:
            deleted_path.unlink()
        except Exception:
            pass

    s = await app.db.get_settings(user_id)
    refs = await app.db.list_references(user_id)
    if s.reference_id == ref_id:
        s.reference_id = refs[0].id if refs else None
        await app.db.save_settings(user_id, s)

    await cb.answer("Референс удалён")
    if cb.message:
        await cb.message.edit_reply_markup(reply_markup=references_kb(refs, s.reference_id))


# --- Seed-VC Settings ---


@router.callback_query(F.data == "seed:settings")
async def cb_seed_settings(cb: CallbackQuery, app: AppContext) -> None:
    s = await app.db.get_settings(cb.from_user.id)
    await cb.answer()
    if cb.message:
        await cb.message.edit_text(
            render_seed_settings_text(s, app.settings.seed_vc_model),
            reply_markup=seed_vc_settings_kb(s),
        )


@router.callback_query(F.data.startswith("seed:steps:"))
async def cb_seed_steps(cb: CallbackQuery, app: AppContext) -> None:
    steps = int(cb.data.split(":")[2])
    s = await app.db.get_settings(cb.from_user.id)
    s.seed_diffusion_steps = steps
    await app.db.save_settings(cb.from_user.id, s)
    await cb.answer(f"Шаги диффузии: {steps}")
    if cb.message:
        await cb.message.edit_text(
            render_seed_settings_text(s, app.settings.seed_vc_model),
            reply_markup=seed_vc_settings_kb(s),
        )


@router.callback_query(F.data.startswith("seed:toggle:"))
async def cb_seed_toggle(cb: CallbackQuery, app: AppContext) -> None:
    what = cb.data.split(":")[2]
    s = await app.db.get_settings(cb.from_user.id)
    if what == "auto_f0":
        s.seed_auto_f0_adjust = not s.seed_auto_f0_adjust
    elif what == "output_format":
        s.output_format = "audio" if s.output_format == "voice" else "voice"
    await app.db.save_settings(cb.from_user.id, s)
    await cb.answer("Сохранено")
    if cb.message:
        await cb.message.edit_text(
            render_seed_settings_text(s, app.settings.seed_vc_model),
            reply_markup=seed_vc_settings_kb(s),
        )
