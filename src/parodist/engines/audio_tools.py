from __future__ import annotations

import asyncio
import json
from pathlib import Path


class FFmpegError(RuntimeError):
    """Raised when an ffmpeg/ffprobe command fails."""


async def _run_cmd(*args: str) -> str:
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    if proc.returncode != 0:
        err_msg = stderr.decode("utf-8", errors="replace").strip()
        raise FFmpegError(f"Command failed ({proc.returncode}): {err_msg[-600:]}")
    return stdout.decode("utf-8", errors="replace")


async def probe_duration(media_path: Path) -> float:
    """Return media duration in seconds using ffprobe."""
    out = await _run_cmd(
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        str(media_path),
    )
    data = json.loads(out)
    return float(data.get("format", {}).get("duration", 0.0))


async def to_wav(input_path: Path, output_wav: Path, sample_rate: int = 48000, mono: bool = False) -> Path:
    """Convert any audio/video file to PCM WAV."""
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(input_path),
        "-vn",
        "-ar",
        str(sample_rate),
    ]
    if mono:
        cmd += ["-ac", "1"]
    cmd += ["-c:a", "pcm_s16le", str(output_wav)]
    await _run_cmd(*cmd)
    return output_wav


async def to_ogg_opus(input_path: Path, output_ogg: Path, bitrate: str = "64k") -> Path:
    """Encode audio to Telegram-native OGG Opus voice note format."""
    output_ogg.parent.mkdir(parents=True, exist_ok=True)
    await _run_cmd(
        "ffmpeg",
        "-y",
        "-i",
        str(input_path),
        "-c:a",
        "libopus",
        "-b:a",
        bitrate,
        "-vbr",
        "on",
        str(output_ogg),
    )
    return output_ogg


async def to_mp3(input_path: Path, output_mp3: Path, bitrate: str = "192k") -> Path:
    """Encode audio to MP3."""
    output_mp3.parent.mkdir(parents=True, exist_ok=True)
    await _run_cmd(
        "ffmpeg",
        "-y",
        "-i",
        str(input_path),
        "-c:a",
        "libmp3lame",
        "-b:a",
        bitrate,
        str(output_mp3),
    )
    return output_mp3


async def replace_video_audio(video_path: Path, audio_path: Path, output_mp4: Path) -> Path:
    """Mux converted audio back into the original video stream."""
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    await _run_cmd(
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-i",
        str(audio_path),
        "-c:v",
        "copy",
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-shortest",
        str(output_mp4),
    )
    return output_mp4


async def mix_stems(
    vocals_path: Path,
    instrumental_path: Path,
    output_mp3: Path,
    vocal_db: float = 0.0,
    inst_db: float = 0.0,
) -> Path:
    """Mix converted vocals and original instrumental with dB gain adjustments."""
    output_mp3.parent.mkdir(parents=True, exist_ok=True)
    filter_complex = (
        f"[0:a]volume={vocal_db:.1f}dB[v];"
        f"[1:a]volume={inst_db:.1f}dB[i];"
        f"[v][i]amix=inputs=2:duration=longest:dropout_transition=0:normalize=0[out]"
    )
    await _run_cmd(
        "ffmpeg",
        "-y",
        "-i",
        str(vocals_path),
        "-i",
        str(instrumental_path),
        "-filter_complex",
        filter_complex,
        "-map",
        "[out]",
        "-c:a",
        "libmp3lame",
        "-b:a",
        "256k",
        str(output_mp3),
    )
    return output_mp3


async def trim_audio(input_path: Path, output_path: Path, start_sec: float, end_sec: float) -> Path:
    """Trim audio from start_sec to end_sec."""
    if end_sec <= start_sec:
        raise ValueError("Время окончания должно быть больше времени начала.")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    await _run_cmd(
        "ffmpeg",
        "-y",
        "-ss",
        f"{start_sec:.3f}",
        "-to",
        f"{end_sec:.3f}",
        "-i",
        str(input_path),
        "-c:a",
        "libmp3lame",
        "-b:a",
        "192k",
        str(output_path),
    )
    return output_path


async def change_speed(input_path: Path, output_path: Path, speed: float) -> Path:
    """Change playback speed (0.5x .. 2.0x) while preserving pitch."""
    speed = max(0.5, min(2.0, speed))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    await _run_cmd(
        "ffmpeg",
        "-y",
        "-i",
        str(input_path),
        "-filter:a",
        f"atempo={speed:.3f}",
        "-c:a",
        "libmp3lame",
        "-b:a",
        "192k",
        str(output_path),
    )
    return output_path


async def compress_audio(input_path: Path, output_path: Path, bitrate: str = "64k") -> Path:
    """Compress audio to a smaller MP3 file."""
    return await to_mp3(input_path, output_path, bitrate=bitrate)
