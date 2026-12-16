from __future__ import annotations

import asyncio
import math
import struct
import wave
from pathlib import Path

import numpy as np
import pytest

from parodist.engines import audio_tools
from parodist.engines.effects import apply_effects
from parodist.engines.router import VoiceConversionRouter
from parodist.engines.seed_vc import _crossfade
from parodist.engines.silero import normalize_text_numbers, split_text_chunks
from parodist.engines.youtube import extract_youtube_url
from parodist.queue import JobQueue, QueueLimitError
from parodist.storage.db import Database, EffectSettings
from parodist.storage.models_catalog import ModelsCatalog


def _make_sine_wav(path: Path, duration_sec: float = 2.0, sr: int = 16000) -> Path:
    n_samples = int(duration_sec * sr)
    with wave.open(str(path), "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        frames = bytearray()
        for i in range(n_samples):
            val = int(12000 * math.sin(2 * math.pi * 440.0 * i / sr))
            frames.extend(struct.pack("<h", val))
        wf.writeframes(bytes(frames))
    return path


class _FakeAdapter:
    """Mock adapter to verify VoiceConversionRouter VRAM switching & unloading."""

    def __init__(self, tag: str) -> None:
        self.tag = tag
        self.is_loaded = False
        self.unload_count = 0
        self.convert_count = 0

    def unload(self) -> None:
        if self.is_loaded:
            self.unload_count += 1
        self.is_loaded = False

    def convert(self, input_wav: Path, output_wav: Path, **kwargs) -> Path:
        self.is_loaded = True
        self.convert_count += 1
        output_wav.write_bytes(f"{self.tag}:{input_wav.name}".encode())
        return output_wav


def test_models_catalog_scan_search_and_hot_reload(tmp_path: Path) -> None:
    geralt = tmp_path / "Games" / "Geralt"
    geralt.mkdir(parents=True)
    (geralt / "geralt.pth").write_bytes(b"fake-pth")
    (geralt / "geralt.index").write_bytes(b"fake-idx")
    (geralt / "info.txt").write_text("Геральт\nВедьмак из Ривии\nmale\n", encoding="utf-8")

    catalog = ModelsCatalog(tmp_path)
    assert catalog.total_count == 1
    assert catalog.list_categories() == ["Games"]

    found = catalog.search("ведьмак")
    assert len(found) == 1
    assert found[0].name == "Геральт"
    assert found[0].gender == "male"
    assert found[0].index_path is not None

    glados = tmp_path / "Games" / "GLaDOS"
    glados.mkdir(parents=True)
    (glados / "glados.pth").write_bytes(b"fake-pth-2")
    assert catalog.reload() == 2
    assert len(catalog.search("glados")) == 1


async def test_database_settings_presets_and_references(tmp_path: Path) -> None:
    db = Database(tmp_path / "test.db")
    await db.init()
    try:
        s = await db.get_settings(123)
        assert s.engine == "rvc"
        assert s.seed_diffusion_steps == 30
        assert s.seed_auto_f0_adjust is True

        s.pitch = 12
        s.engine = "seed_vc"
        s.seed_diffusion_steps = 50
        s.seed_semi_tone_shift = -2
        s.cover_mode = True
        s.effects.reverb_on = True
        await db.save_settings(123, s)
        await db.save_preset(123, "Cover +12", s)

        loaded = await db.get_settings(123)
        assert loaded.engine == "seed_vc"
        assert loaded.seed_diffusion_steps == 50
        assert loaded.seed_semi_tone_shift == -2

        # Seed-VC voice references CRUD
        ref_file = tmp_path / "ref1.wav"
        ref_file.write_bytes(b"wav-data")
        ref = await db.add_reference(123, "Мой голос", ref_file, 12.5)
        assert ref.name == "Мой голос"
        assert ref.duration_sec == 12.5

        refs = await db.list_references(123)
        assert len(refs) == 1
        assert (await db.get_reference(123, ref.id)) == ref

        deleted_path = await db.delete_reference(123, ref.id)
        assert deleted_path == ref_file
        assert await db.list_references(123) == []

        # Presets & reset
        await db.reset_settings(123)
        after_reset = await db.get_settings(123)
        assert after_reset.pitch == 0
        assert after_reset.engine == "rvc"

        assert await db.list_presets(123) == ["Cover +12"]
        restored = await db.load_preset(123, "Cover +12")
        assert restored is not None
        assert restored.pitch == 12
        assert await db.delete_preset(123, "Cover +12") is True
    finally:
        await db.close()


def test_voice_conversion_router_vram_switching(tmp_path: Path) -> None:
    fake_rvc = _FakeAdapter("rvc")
    fake_seed = _FakeAdapter("seed")
    router = VoiceConversionRouter(rvc=fake_rvc, seed_vc=fake_seed)  # type: ignore[arg-type]

    src = tmp_path / "in.wav"
    src.write_bytes(b"src")
    ref = tmp_path / "ref.wav"
    ref.write_bytes(b"ref")
    pth = tmp_path / "m.pth"
    pth.write_bytes(b"pth")

    # 1. Run RVC
    router.convert_rvc(src, tmp_path / "out1.wav", pth_path=pth)
    assert router.active_engine == "rvc"
    assert fake_rvc.is_loaded is True
    assert fake_seed.is_loaded is False

    # 2. Switch to Seed-VC -> RVC must be unloaded automatically
    router.convert_seed_vc(src, tmp_path / "out2.wav", reference_wav=ref)
    assert router.active_engine == "seed_vc"
    assert fake_rvc.is_loaded is False
    assert fake_rvc.unload_count == 1
    assert fake_seed.is_loaded is True

    # 3. Switch back to RVC -> Seed-VC must be unloaded automatically
    router.convert_rvc(src, tmp_path / "out3.wav", pth_path=pth)
    assert router.active_engine == "rvc"
    assert fake_seed.is_loaded is False
    assert fake_seed.unload_count == 1
    assert fake_rvc.is_loaded is True

    # 4. Disabled Seed-VC raises clear error
    rvc_only = VoiceConversionRouter(rvc=fake_rvc, seed_vc=None)  # type: ignore[arg-type]
    with pytest.raises(RuntimeError):
        rvc_only.convert_seed_vc(src, tmp_path / "out4.wav", reference_wav=ref)


def test_seed_vc_crossfade() -> None:
    c1 = np.ones(100, dtype=np.float32)
    c2 = np.zeros(100, dtype=np.float32)
    blended = _crossfade(c1, c2.copy(), overlap=20)
    assert blended.shape == (100,)
    assert blended[0] > 0.9
    assert blended[19] < 0.1
    assert blended[50] == 0.0


async def test_job_queue_limits() -> None:
    q = JobQueue(max_concurrent=1, max_per_user=2)

    async def hold() -> None:
        async with q.acquire(42):
            await asyncio.sleep(0.15)

    t1 = asyncio.create_task(hold())
    t2 = asyncio.create_task(hold())
    await asyncio.sleep(0.03)

    with pytest.raises(QueueLimitError):
        async with q.acquire(42):
            pass

    await asyncio.gather(t1, t2)
    assert q.active_jobs == 0
    assert q.waiting_jobs == 0


def test_silero_text_helpers() -> None:
    assert "двадцать" in normalize_text_numbers("У меня 20 яблок", lang="ru")
    long_text = "Привет мир! " * 120
    chunks = split_text_chunks(long_text, max_chars=200)
    assert len(chunks) > 1
    assert all(len(c) <= 200 for c in chunks)


def test_youtube_url_extraction() -> None:
    assert extract_youtube_url("Сделай кавер https://youtu.be/dQw4w9WgXcQ плиз") == "https://youtu.be/dQw4w9WgXcQ"
    assert extract_youtube_url("просто текст") is None


async def test_ffmpeg_and_pedalboard_pipeline(tmp_path: Path) -> None:
    src = _make_sine_wav(tmp_path / "src.wav", duration_sec=2.0)
    dur = await audio_tools.probe_duration(src)
    assert 1.8 <= dur <= 2.2

    trimmed = await audio_tools.trim_audio(src, tmp_path / "trim.mp3", 0.5, 1.5)
    assert trimmed.is_file()
    assert 0.8 <= await audio_tools.probe_duration(trimmed) <= 1.2

    sped = await audio_tools.change_speed(src, tmp_path / "fast.mp3", 2.0)
    assert sped.is_file()
    assert 0.8 <= await audio_tools.probe_duration(sped) <= 1.2

    fx_out = apply_effects(
        src,
        tmp_path / "fx.wav",
        EffectSettings(reverb_on=True, compressor_on=True, highpass_on=True),
    )
    assert fx_out.is_file()
    assert fx_out.stat().st_size > src.stat().st_size
