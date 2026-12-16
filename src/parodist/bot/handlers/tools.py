from __future__ import annotations

import asyncio
import logging
import shutil
import tempfile
from pathlib import Path

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, FSInputFile, Message

from parodist.bot.context import AppContext
from parodist.bot.keyboards import tools_menu_kb
from parodist.bot.states import BotStates
from parodist.engines import audio_tools
from parodist.engines.youtube import download_youtube_audio, extract_youtube_url
from parodist.queue import QueueLimitError

logger = logging.getLogger(__name__)
router = Router(name="tools")


async def _download_telegram_audio(message: Message, dest_dir: Path) -> Path | None:
    file_id = None
    ext = ".bin"
    if message.voice:
        file_id, ext = message.voice.file_id, ".ogg"
    elif message.audio:
        file_id, ext = message.audio.file_id, Path(message.audio.file_name or "a.mp3").suffix or ".mp3"
    elif message.document:
        file_id, ext = message.document.file_id, Path(message.document.file_name or "d.bin").suffix or ".bin"
    elif message.video:
        file_id, ext = message.video.file_id, ".mp4"
    elif message.video_note:
        file_id, ext = message.video_note.file_id, ".mp4"

    if not file_id or not message.bot:
        return None
    tg_file = await message.bot.get_file(file_id)
    out = dest_dir / f"input{ext}"
    await message.bot.download_file(tg_file.file_path, destination=out)
    return out


# --- Track separation (/separate) ---


@router.message(Command("separate"))
async def cmd_separate(message: Message, state: FSMContext) -> None:
    await state.set_state(BotStates.waiting_separate_media)
    await message.answer(
        "🎼 <b>Разделение трека на вокал и инструментал</b>\n\n"
        "Отправь аудиофайл, голосовое, видео или ссылку на YouTube — верну два файла: "
        "<b>Vocals</b> и <b>Instrumental</b>."
    )


@router.callback_query(F.data == "cover:separate")
async def cb_separate(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(BotStates.waiting_separate_media)
    await cb.answer()
    if cb.message:
        await cb.message.answer(
            "🎼 Отправь аудиофайл, видео или ссылку на YouTube — разделю на <b>Vocals</b> и <b>Instrumental</b>."
        )


@router.message(BotStates.waiting_separate_media)
async def msg_separate_media(message: Message, state: FSMContext, app: AppContext) -> None:
    assert message.from_user is not None
    yt_url = extract_youtube_url(message.text or "") if message.text else None
    has_media = any((message.audio, message.voice, message.video, message.video_note, message.document))
    if not yt_url and not has_media:
        await message.answer("Отправь аудио/видео файл или ссылку на YouTube (или /menu для отмены).")
        return

    await state.clear()
    user_id = message.from_user.id
    s = await app.db.get_settings(user_id)
    status_msg = await message.answer("⏳ Ставлю разделение трека в очередь...")
    work_dir = Path(tempfile.mkdtemp(prefix="sep_", dir=app.settings.temp_dir))

    try:
        async with app.queue.acquire(user_id) as pos:
            if pos > 0:
                await status_msg.edit_text(f"⏳ В очереди (позиция #{pos})...")

            if yt_url:
                await status_msg.edit_text("📥 Скачиваю аудио с YouTube...")
                input_path, title = await download_youtube_audio(
                    yt_url, work_dir / "yt", app.settings.max_audio_duration_sec
                )
            else:
                await status_msg.edit_text("📥 Скачиваю файл...")
                raw = await _download_telegram_audio(message, work_dir)
                if raw is None:
                    raise RuntimeError("Не удалось скачать файл из Telegram.")
                input_path = work_dir / "input.wav"
                await audio_tools.to_wav(raw, input_path)
                title = (message.audio.title if message.audio else None) or "track"

            dur = await audio_tools.probe_duration(input_path)
            if dur > app.settings.max_audio_duration_sec:
                raise ValueError(
                    f"Длительность ({int(dur)}с) превышает лимит ({app.settings.max_audio_duration_sec}с)."
                )

            await status_msg.edit_text("🎼 Разделяю вокал и инструментал (UVR5)...")
            res = await asyncio.to_thread(
                app.separator.separate_vocals,
                input_path,
                work_dir / "stems",
                s.de_reverb,
            )

            vocals_mp3 = work_dir / "vocals.mp3"
            inst_mp3 = work_dir / "instrumental.mp3"
            await audio_tools.to_mp3(res.vocals, vocals_mp3, bitrate="256k")
            await audio_tools.to_mp3(res.instrumental, inst_mp3, bitrate="256k")

            await message.answer_audio(
                audio=FSInputFile(vocals_mp3),
                title=f"{title} (Vocals)",
            )
            await message.answer_audio(
                audio=FSInputFile(inst_mp3),
                title=f"{title} (Instrumental)",
            )
            await status_msg.delete()
    except QueueLimitError as exc:
        await status_msg.edit_text(f"⚠️ {exc}")
    except Exception as exc:
        logger.exception("Separation failed")
        await status_msg.edit_text(f"❌ Ошибка разделения: <code>{exc}</code>")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


# --- Audio tools (from RVC_TG_Bot_improve: trim, speed, compress) ---


@router.callback_query(F.data == "tools:menu")
async def cb_tools_menu(cb: CallbackQuery) -> None:
    await cb.answer()
    if cb.message:
        await cb.message.edit_text(
            "🛠 <b>Аудио-инструменты (FFmpeg)</b>\n\n"
            "Быстрая обработка без нейросетей: обрезка, изменение скорости или сжатие файла.",
            reply_markup=tools_menu_kb(),
        )


@router.callback_query(F.data.startswith("tools:pick:"))
async def cb_tools_pick(cb: CallbackQuery, state: FSMContext) -> None:
    tool = cb.data.split(":")[2]
    await state.set_state(BotStates.waiting_tool_media)
    await state.update_data(tool_name=tool)
    await cb.answer()
    labels = {
        "trim": "✂️ Отправь аудио или голосовое, которое нужно <b>обрезать</b>:",
        "speed": "⏩ Отправь аудио или голосовое, чтобы <b>изменить скорость</b>:",
        "compress": "🗜 Отправь аудио или голосовое, чтобы <b>сжать в компактный MP3 (64k)</b>:",
    }
    if cb.message:
        await cb.message.answer(labels.get(tool, "Отправь аудиофайл:"))


@router.message(BotStates.waiting_tool_media)
async def msg_tool_media(message: Message, state: FSMContext, app: AppContext) -> None:
    data = await state.get_data()
    tool = data.get("tool_name")
    work_dir = Path(tempfile.mkdtemp(prefix="tool_", dir=app.settings.temp_dir))
    raw = await _download_telegram_audio(message, work_dir)
    if raw is None:
        shutil.rmtree(work_dir, ignore_errors=True)
        await message.answer("Отправь аудиофайл или голосовое (или /menu для отмены).")
        return

    if tool == "compress":
        await state.clear()
        status_msg = await message.answer("🗜 Сжимаю аудио...")
        try:
            out = work_dir / "compressed.mp3"
            await audio_tools.compress_audio(raw, out, bitrate="64k")
            await message.answer_audio(audio=FSInputFile(out), title="Compressed (64k)")
            await status_msg.delete()
        except Exception as exc:
            await status_msg.edit_text(f"❌ Ошибка сжатия: <code>{exc}</code>")
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)
        return

    if tool == "trim":
        dur = await audio_tools.probe_duration(raw)
        await state.set_state(BotStates.waiting_trim_range)
        await state.update_data(work_dir=str(work_dir), raw_path=str(raw))
        await message.answer(
            f"✂️ Длительность файла: <b>{dur:.1f} сек</b>.\n"
            "Введи отрезок в секундах через пробел или дефис, например: <code>5 20</code> или <code>10-35.5</code>"
        )
        return

    if tool == "speed":
        await state.set_state(BotStates.waiting_speed_value)
        await state.update_data(work_dir=str(work_dir), raw_path=str(raw))
        await message.answer("⏩ Введи множитель скорости от <code>0.5</code> до <code>2.0</code> (например <code>1.25</code>):")


@router.message(BotStates.waiting_trim_range, F.text)
async def msg_trim_range(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    work_dir = Path(data["work_dir"])
    raw = Path(data["raw_path"])
    parts = (message.text or "").replace("-", " ").replace(",", ".").split()
    try:
        if len(parts) != 2:
            raise ValueError()
        start_s, end_s = float(parts[0]), float(parts[1])
        if start_s < 0 or end_s <= start_s:
            raise ValueError()
    except ValueError:
        await message.answer("⚠️ Формат: <code>начало конец</code> в секундах, например <code>5 20</code>.")
        return

    await state.clear()
    try:
        out = work_dir / "trimmed.mp3"
        await audio_tools.trim_audio(raw, out, start_s, end_s)
        await message.answer_audio(audio=FSInputFile(out), title=f"Trimmed {start_s:.1f}-{end_s:.1f}s")
    except Exception as exc:
        await message.answer(f"❌ Ошибка обрезки: <code>{exc}</code>")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


@router.message(BotStates.waiting_speed_value, F.text)
async def msg_speed_value(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    work_dir = Path(data["work_dir"])
    raw = Path(data["raw_path"])
    try:
        speed = float((message.text or "").strip().replace(",", "."))
        if not (0.5 <= speed <= 2.0):
            raise ValueError()
    except ValueError:
        await message.answer("⚠️ Введи число от <code>0.5</code> до <code>2.0</code>.")
        return

    await state.clear()
    try:
        out = work_dir / "speed.mp3"
        await audio_tools.change_speed(raw, out, speed)
        await message.answer_audio(audio=FSInputFile(out), title=f"Speed {speed:.2f}x")
    except Exception as exc:
        await message.answer(f"❌ Ошибка изменения скорости: <code>{exc}</code>")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
