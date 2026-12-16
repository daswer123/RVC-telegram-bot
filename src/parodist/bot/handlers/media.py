from __future__ import annotations

import asyncio
import logging
import shutil
import tempfile
from pathlib import Path

from aiogram import F, Router
from aiogram.types import FSInputFile, Message

from parodist.bot.context import AppContext
from parodist.engines import audio_tools
from parodist.engines.effects import apply_effects
from parodist.engines.youtube import download_youtube_audio, extract_youtube_url
from parodist.queue import QueueLimitError

logger = logging.getLogger(__name__)
router = Router(name="media")


async def _run_rvc_pipeline(
    message: Message,
    app: AppContext,
    input_media: Path | None,
    youtube_url: str | None,
    is_video: bool,
    is_video_note: bool,
    force_cover: bool = False,
) -> None:
    assert message.from_user is not None
    user_id = message.from_user.id
    s = await app.db.get_settings(user_id)
    char = app.catalog.get(s.character_id) or app.catalog.first()

    if char is None:
        await message.answer(
            "📂 В папке <code>MODELS/</code> пока нет ни одной голосовой модели (.pth).\n"
            "Добавь модель и нажми /reload."
        )
        return

    cover_mode = force_cover or s.cover_mode
    status_msg = await message.answer("⏳ Ставлю задачу в очередь...")
    work_dir = Path(tempfile.mkdtemp(prefix="rvc_", dir=app.settings.temp_dir))

    try:
        async with app.queue.acquire(user_id) as pos:
            if pos > 0:
                await status_msg.edit_text(f"⏳ В очереди (позиция #{pos})...")

            title = char.name
            if youtube_url:
                await status_msg.edit_text("📥 Скачиваю аудио с YouTube...")
                src_wav, yt_title = await download_youtube_audio(
                    youtube_url, work_dir / "yt", app.settings.max_audio_duration_sec
                )
                title = f"{yt_title} ({char.name} AI Cover)"
            else:
                assert input_media is not None
                await status_msg.edit_text("🔄 Подготавливаю аудио...")
                src_wav = work_dir / "source.wav"
                await audio_tools.to_wav(input_media, src_wav)
                if message.audio and message.audio.title:
                    title = f"{message.audio.title} ({char.name})"

            dur = await audio_tools.probe_duration(src_wav)
            if dur > app.settings.max_audio_duration_sec:
                raise ValueError(
                    f"Файл слишком длинный ({int(dur)}с). Лимит: {app.settings.max_audio_duration_sec}с."
                )

            instrumental_wav: Path | None = None
            vocal_input = src_wav

            if cover_mode:
                await status_msg.edit_text("🎼 Отделяю вокал от инструментала (UVR5)...")
                stems = await asyncio.to_thread(
                    app.separator.separate_vocals,
                    src_wav,
                    work_dir / "stems",
                    s.de_reverb,
                )
                vocal_input = stems.vocals
                instrumental_wav = stems.instrumental

            await status_msg.edit_text(
                f"🎭 Преобразую голос в <b>{char.name}</b> ({s.f0_method}, pitch {s.pitch:+d})..."
            )
            converted_wav = work_dir / "converted.wav"
            await asyncio.to_thread(
                app.rvc.convert,
                vocal_input,
                converted_wav,
                char.pth_path,
                char.index_path,
                s.pitch,
                s.f0_method,
                s.index_rate,
                s.filter_radius,
                s.rms_mix_rate,
                s.protect,
            )

            final_wav = converted_wav
            if s.effects.any_enabled():
                await status_msg.edit_text("🎛 Применяю эффекты (Pedalboard)...")
                fx_wav = work_dir / "fx.wav"
                await asyncio.to_thread(apply_effects, final_wav, fx_wav, s.effects)
                final_wav = fx_wav

            if s.speech_speed != 1.0 and not cover_mode and not is_video:
                sped_mp3 = work_dir / "sped.mp3"
                sped_wav = work_dir / "sped.wav"
                await audio_tools.change_speed(final_wav, sped_mp3, s.speech_speed)
                await audio_tools.to_wav(sped_mp3, sped_wav)
                final_wav = sped_wav

            if cover_mode and instrumental_wav is not None:
                await status_msg.edit_text("🎚 Свожу вокал с инструменталом...")
                mixed_mp3 = work_dir / "ai_cover.mp3"
                await audio_tools.mix_stems(
                    final_wav,
                    instrumental_wav,
                    mixed_mp3,
                    vocal_db=s.vocal_volume_db,
                    inst_db=s.instrumental_volume_db,
                )
                await message.answer_audio(
                    audio=FSInputFile(mixed_mp3),
                    title=title,
                    caption=f"🎵 AI-кавер · <b>{char.name}</b>",
                )
            elif is_video and input_media is not None:
                await status_msg.edit_text("🎬 Собираю видео с новым голосом...")
                out_mp4 = work_dir / "result.mp4"
                await audio_tools.replace_video_audio(input_media, final_wav, out_mp4)
                if is_video_note:
                    await message.answer_video_note(video_note=FSInputFile(out_mp4))
                else:
                    await message.answer_video(
                        video=FSInputFile(out_mp4),
                        caption=f"🎭 {char.name}",
                    )
            elif s.output_format == "voice" and message.voice is not None:
                out_ogg = work_dir / "result.ogg"
                await audio_tools.to_ogg_opus(final_wav, out_ogg)
                await message.answer_voice(
                    voice=FSInputFile(out_ogg),
                    caption=f"🎭 {char.name}",
                )
            else:
                out_mp3 = work_dir / "result.mp3"
                await audio_tools.to_mp3(final_wav, out_mp3)
                await message.answer_audio(
                    audio=FSInputFile(out_mp3),
                    title=title,
                    caption=f"🎭 {char.name}",
                )

            await status_msg.delete()
    except QueueLimitError as exc:
        await status_msg.edit_text(f"⚠️ {exc}")
    except Exception as exc:
        logger.exception("Media processing failed")
        await status_msg.edit_text(f"❌ Ошибка обработки: <code>{exc}</code>")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
        if input_media is not None and input_media.parent.name.startswith("dl_"):
            shutil.rmtree(input_media.parent, ignore_errors=True)


@router.message(F.voice | F.audio | F.video | F.video_note)
async def handle_media(message: Message, app: AppContext) -> None:
    assert message.bot is not None
    dl_dir = Path(tempfile.mkdtemp(prefix="dl_", dir=app.settings.temp_dir))
    is_video = bool(message.video or message.video_note)
    is_video_note = bool(message.video_note)

    if message.voice:
        file_id, ext = message.voice.file_id, ".ogg"
    elif message.audio:
        file_id = message.audio.file_id
        ext = Path(message.audio.file_name or "audio.mp3").suffix or ".mp3"
    elif message.video:
        file_id, ext = message.video.file_id, ".mp4"
    else:
        assert message.video_note is not None
        file_id, ext = message.video_note.file_id, ".mp4"

    tg_file = await message.bot.get_file(file_id)
    local_path = dl_dir / f"in{ext}"
    await message.bot.download_file(tg_file.file_path, destination=local_path)

    await _run_rvc_pipeline(
        message=message,
        app=app,
        input_media=local_path,
        youtube_url=None,
        is_video=is_video,
        is_video_note=is_video_note,
    )


@router.message(F.text)
async def handle_youtube_link(message: Message, app: AppContext) -> None:
    url = extract_youtube_url(message.text or "")
    if not url:
        return
    # YouTube links default to AI cover mode so songs automatically split vocals + instrumental
    await _run_rvc_pipeline(
        message=message,
        app=app,
        input_media=None,
        youtube_url=url,
        is_video=False,
        is_video_note=False,
        force_cover=True,
    )
