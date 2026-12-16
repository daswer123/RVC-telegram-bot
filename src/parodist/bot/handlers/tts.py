from __future__ import annotations

import asyncio
import logging
import shutil
import tempfile
from pathlib import Path

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, Message

from parodist.bot.context import AppContext
from parodist.bot.keyboards import tts_menu_kb
from parodist.bot.states import BotStates
from parodist.engines import audio_tools
from parodist.engines.effects import apply_effects
from parodist.queue import QueueLimitError

logger = logging.getLogger(__name__)
router = Router(name="tts")


def _tts_text(s) -> str:
    return (
        "🗣 <b>Локальная озвучка (Silero TTS)</b>\n\n"
        "Текст сначала озвучивается через <b>Silero TTS v5.6</b> (100% локально), "
        "а затем переносится в голос выбранного RVC-персонажа.\n"
        "💡 Подсказка: для явного ударения ставь <code>+</code> перед гласной (<code>з+амок</code>).\n\n"
        f"• Язык: <code>{s.silero_language}</code>\n"
        f"• Базовый диктор Silero: <code>{s.silero_speaker}</code>"
    )


@router.callback_query(F.data == "tts:menu")
async def cb_tts_menu(cb: CallbackQuery, app: AppContext) -> None:
    s = await app.db.get_settings(cb.from_user.id)
    speakers = app.silero.available_speakers(s.silero_language)
    await cb.answer()
    if cb.message:
        await cb.message.edit_text(_tts_text(s), reply_markup=tts_menu_kb(s, speakers))


@router.callback_query(F.data == "tts:toggle_lang")
async def cb_tts_toggle_lang(cb: CallbackQuery, app: AppContext) -> None:
    s = await app.db.get_settings(cb.from_user.id)
    s.silero_language = "en" if s.silero_language == "ru" else "ru"
    speakers = app.silero.available_speakers(s.silero_language)
    s.silero_speaker = speakers[0]
    await app.db.save_settings(cb.from_user.id, s)
    await cb.answer(f"Язык: {s.silero_language}")
    if cb.message:
        await cb.message.edit_text(_tts_text(s), reply_markup=tts_menu_kb(s, speakers))


@router.callback_query(F.data.startswith("tts:speaker:"))
async def cb_tts_speaker(cb: CallbackQuery, app: AppContext) -> None:
    speaker = cb.data.split(":")[2]
    s = await app.db.get_settings(cb.from_user.id)
    speakers = app.silero.available_speakers(s.silero_language)
    if speaker in speakers:
        s.silero_speaker = speaker
        await app.db.save_settings(cb.from_user.id, s)
    await cb.answer(f"Диктор: {speaker}")
    if cb.message:
        await cb.message.edit_text(_tts_text(s), reply_markup=tts_menu_kb(s, speakers))


@router.callback_query(F.data == "tts:input")
async def cb_tts_input(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(BotStates.waiting_tts_text)
    await cb.answer()
    if cb.message:
        await cb.message.answer(
            "✍️ Отправь текст для озвучки (до 3000 символов). "
            "Можно ставить <code>+</code> перед ударной гласной."
        )


@router.message(BotStates.waiting_tts_text, F.text)
async def msg_tts_text(message: Message, state: FSMContext, app: AppContext) -> None:
    assert message.from_user is not None
    text = (message.text or "").strip()
    if not text:
        await message.answer("Пустой текст. Попробуй ещё раз.")
        return
    if len(text) > 3000:
        await message.answer("⚠️ Слишком длинный текст (максимум 3000 символов).")
        return

    await state.clear()
    user_id = message.from_user.id
    s = await app.db.get_settings(user_id)
    use_seed_vc = app.vc.seed_vc_enabled and s.engine == "seed_vc"
    char = app.catalog.get(s.character_id) if not use_seed_vc else None
    ref = await app.db.get_reference(user_id, s.reference_id) if use_seed_vc else None

    status_msg = await message.answer("⏳ Ставлю задачу озвучки в очередь...")
    work_dir = Path(tempfile.mkdtemp(prefix="tts_", dir=app.settings.temp_dir))

    try:
        async with app.queue.acquire(user_id) as pos:
            if pos > 0:
                await status_msg.edit_text(f"⏳ В очереди (позиция #{pos})...")

            await status_msg.edit_text("🗣 Генерирую речь через Silero TTS...")
            silero_wav = work_dir / "silero.wav"
            await asyncio.to_thread(
                app.silero.synthesize,
                text,
                silero_wav,
                s.silero_speaker,
                s.silero_language,
            )

            current_wav = silero_wav
            if s.speech_speed != 1.0:
                sped_mp3 = work_dir / "sped.mp3"
                sped_wav = work_dir / "sped.wav"
                await audio_tools.change_speed(current_wav, sped_mp3, s.speech_speed)
                await audio_tools.to_wav(sped_mp3, sped_wav)
                current_wav = sped_wav

            if use_seed_vc and ref is not None and ref.file_path.is_file():
                await status_msg.edit_text(
                    f"✨ Переношу речь в референс <b>{ref.name}</b> (Seed-VC)..."
                )
                vc_wav = work_dir / "seed_vc.wav"
                await asyncio.to_thread(
                    app.vc.convert_seed_vc,
                    current_wav,
                    vc_wav,
                    ref.file_path,
                    s.seed_diffusion_steps,
                    s.seed_cfg_rate,
                    s.seed_auto_f0_adjust,
                    s.seed_semi_tone_shift,
                )
                current_wav = vc_wav
            elif char is not None:
                await status_msg.edit_text(f"🎭 Переношу голос в <b>{char.name}</b> (RVC)...")
                rvc_wav = work_dir / "rvc.wav"
                await asyncio.to_thread(
                    app.vc.convert_rvc,
                    current_wav,
                    rvc_wav,
                    char.pth_path,
                    char.index_path,
                    s.pitch,
                    s.f0_method,
                    s.index_rate,
                    s.filter_radius,
                    s.rms_mix_rate,
                    s.protect,
                )
                current_wav = rvc_wav

            if s.effects.any_enabled():
                await status_msg.edit_text("🎛 Применяю эффекты...")
                fx_wav = work_dir / "fx.wav"
                await asyncio.to_thread(apply_effects, current_wav, fx_wav, s.effects)
                current_wav = fx_wav

            if use_seed_vc and ref is not None:
                label = f"{ref.name} (Seed-VC)"
            elif char is not None:
                label = char.name
            else:
                label = f"Silero ({s.silero_speaker})"
            if s.output_format == "voice":
                out_file = work_dir / "result.ogg"
                await audio_tools.to_ogg_opus(current_wav, out_file)
                await message.answer_voice(
                    voice=FSInputFile(out_file),
                    caption=f"🗣 {label}",
                )
            else:
                out_file = work_dir / f"{label}.mp3"
                await audio_tools.to_mp3(current_wav, out_file)
                await message.answer_audio(
                    audio=FSInputFile(out_file),
                    title=label,
                )
            await status_msg.delete()
    except QueueLimitError as exc:
        await status_msg.edit_text(f"⚠️ {exc}")
    except Exception as exc:
        logger.exception("TTS processing failed")
        await status_msg.edit_text(f"❌ Ошибка озвучки: <code>{exc}</code>")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
