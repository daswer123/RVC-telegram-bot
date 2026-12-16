from __future__ import annotations

import asyncio
import re
from pathlib import Path

YOUTUBE_URL_RE = re.compile(
    r"(https?://)?(www\.)?(youtube\.com/watch\?v=|youtu\.be/|music\.youtube\.com/watch\?v=|youtube\.com/shorts/)[\w\-]+"
)


def extract_youtube_url(text: str) -> str | None:
    match = YOUTUBE_URL_RE.search(text or "")
    if not match:
        return None
    url = match.group(0)
    if not url.startswith("http"):
        url = "https://" + url
    return url


def _download_sync(url: str, output_dir: Path, max_duration_sec: int) -> tuple[Path, str]:
    import yt_dlp

    output_dir.mkdir(parents=True, exist_ok=True)
    ydl_opts = {
        "format": "bestaudio/best",
        "outtmpl": str(output_dir / "%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "wav",
                "preferredquality": "192",
            }
        ],
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=False)
        duration = info.get("duration") or 0
        if duration > max_duration_sec:
            raise ValueError(
                f"Видео слишком длинное ({duration} сек). Лимит: {max_duration_sec} сек."
            )
        title = info.get("title") or "YouTube Audio"
        ydl.download([url])
        video_id = info.get("id")
        wav_path = output_dir / f"{video_id}.wav"
        if not wav_path.is_file():
            # Fallback to any wav in output_dir
            wavs = list(output_dir.glob("*.wav"))
            if not wavs:
                raise RuntimeError("Не удалось скачать аудио с YouTube.")
            wav_path = wavs[0]
        return wav_path, title


async def download_youtube_audio(
    url: str, output_dir: Path, max_duration_sec: int = 600
) -> tuple[Path, str]:
    return await asyncio.to_thread(_download_sync, url, output_dir, max_duration_sec)
