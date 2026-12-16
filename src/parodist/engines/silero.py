from __future__ import annotations

import logging
import re
import threading
from pathlib import Path

import numpy as np
import soundfile as sf
import torch
from num2words import num2words

logger = logging.getLogger(__name__)

SILERO_MODELS: dict[str, dict[str, object]] = {
    "v5_6_ru": {
        "url": "https://models.silero.ai/models/tts/ru/v5_6_ru.pt",
        "filename": "v5_6_ru.pt",
        "lang": "ru",
        "speakers": ["aidar", "baya", "kseniya", "xenia", "eugene"],
    },
    "v4_ru": {
        "url": "https://models.silero.ai/models/tts/ru/v4_ru.pt",
        "filename": "v4_ru.pt",
        "lang": "ru",
        "speakers": ["aidar", "baya", "kseniya", "xenia", "eugene"],
    },
    "v3_en": {
        "url": "https://models.silero.ai/models/tts/en/v3_en.pt",
        "filename": "v3_en.pt",
        "lang": "en",
        "speakers": ["en_0", "en_1", "en_2", "en_3", "en_4", "en_5", "en_6"],
    },
}

_NUM_RE = re.compile(r"\b\d+\b")


def normalize_text_numbers(text: str, lang: str = "ru") -> str:
    """Replace standalone integer numbers with spoken words so Silero pronounces them cleanly."""

    def _repl(match: re.Match[str]) -> str:
        raw = match.group(0)
        if len(raw) > 12:
            return raw
        try:
            return num2words(int(raw), lang=lang)
        except Exception:
            return raw

    return _NUM_RE.sub(_repl, text)


def split_text_chunks(text: str, max_chars: int = 850) -> list[str]:
    """Split long text into Silero-safe chunks along sentence/clause/word boundaries."""
    cleaned = re.sub(r"\s+", " ", text).strip()
    if not cleaned:
        return []
    if len(cleaned) <= max_chars:
        return [cleaned]

    chunks: list[str] = []
    sentences = re.split(r"(?<=[.!?…])\s+", cleaned)
    current = ""

    for sentence in sentences:
        if len(sentence) > max_chars:
            if current:
                chunks.append(current.strip())
                current = ""
            # Split overly long sentence by commas or spaces
            words = sentence.split(" ")
            buf = ""
            for word in words:
                if len(buf) + len(word) + 1 <= max_chars:
                    buf = f"{buf} {word}".strip()
                else:
                    if buf:
                        chunks.append(buf)
                    buf = word[:max_chars]
            if buf:
                current = buf
        elif len(current) + len(sentence) + 1 <= max_chars:
            current = f"{current} {sentence}".strip()
        else:
            if current:
                chunks.append(current.strip())
            current = sentence

    if current:
        chunks.append(current.strip())
    return chunks


class SileroTTSEngine:
    """Local Silero TTS engine (v5.6 RU default, with optional v4_ru / v3_en)."""

    def __init__(self, assets_dir: Path, default_ru_model: str = "v5_6_ru") -> None:
        self.assets_dir = assets_dir
        self.default_ru_model = (
            default_ru_model if default_ru_model in SILERO_MODELS else "v5_6_ru"
        )
        self.sample_rate = 48000
        self._lock = threading.Lock()
        self._models: dict[str, object] = {}

    def _model_key_for_lang(self, lang: str) -> str:
        return "v3_en" if lang == "en" else self.default_ru_model

    def available_speakers(self, lang: str = "ru") -> list[str]:
        key = self._model_key_for_lang(lang)
        return list(SILERO_MODELS[key]["speakers"])  # type: ignore[arg-type]

    def _load_model(self, key: str):
        if key in self._models:
            return self._models[key]

        meta = SILERO_MODELS[key]
        local_file = self.assets_dir / str(meta["filename"])
        self.assets_dir.mkdir(parents=True, exist_ok=True)
        if not local_file.is_file():
            logger.info("Downloading Silero TTS model %s...", key)
            torch.hub.download_url_to_file(str(meta["url"]), str(local_file))

        # Silero runs very fast on CPU and keeps GPU VRAM free for RVC
        device = torch.device("cpu")
        torch.set_num_threads(min(4, max(1, torch.get_num_threads())))
        model = torch.package.PackageImporter(str(local_file)).load_pickle("tts_models", "model")
        model.to(device)
        self._models[key] = model
        logger.info("Silero TTS %s loaded successfully", key)
        return model

    def synthesize(
        self,
        text: str,
        output_wav: Path,
        speaker: str = "baya",
        lang: str = "ru",
    ) -> Path:
        """Synthesize text to a 48 kHz mono WAV file."""
        key = self._model_key_for_lang(lang)
        speakers = self.available_speakers(lang)
        if speaker not in speakers:
            speaker = speakers[0]

        prepared = normalize_text_numbers(text, lang="en" if lang == "en" else "ru")
        chunks = split_text_chunks(prepared, max_chars=850)
        if not chunks:
            raise ValueError("Пустой текст для озвучки.")

        with self._lock:
            model = self._load_model(key)
            audio_parts: list[np.ndarray] = []
            pause = np.zeros(int(self.sample_rate * 0.15), dtype=np.float32)

            for idx, chunk in enumerate(chunks):
                kwargs = {
                    "text": chunk,
                    "speaker": speaker,
                    "sample_rate": self.sample_rate,
                }
                if lang == "ru":
                    kwargs["put_accent"] = True
                    kwargs["put_yo"] = True
                tensor = model.apply_tts(**kwargs)
                audio_parts.append(tensor.detach().cpu().numpy().astype(np.float32))
                if idx < len(chunks) - 1:
                    audio_parts.append(pause)

            full_audio = np.concatenate(audio_parts)
            output_wav.parent.mkdir(parents=True, exist_ok=True)
            sf.write(str(output_wav), full_audio, self.sample_rate)
            return output_wav
