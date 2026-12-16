from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

DEFAULT_VOCAL_MODEL = "Kim_Vocal_2.onnx"
DEFAULT_DEREVERB_MODEL = "UVR-DeEcho-DeReverb.pth"


@dataclass(frozen=True)
class SeparationResult:
    vocals: Path
    instrumental: Path


class AudioSeparatorEngine:
    """Wrapper around python-audio-separator for vocal/instrumental splitting & de-reverb."""

    def __init__(self, uvr_assets_dir: Path, use_autocast: bool = False) -> None:
        self.uvr_assets_dir = uvr_assets_dir
        self.use_autocast = use_autocast
        self._lock = threading.Lock()

    def separate_vocals(
        self,
        input_audio: Path,
        output_dir: Path,
        de_reverb: bool = False,
        model_filename: str = DEFAULT_VOCAL_MODEL,
    ) -> SeparationResult:
        """Split a song into vocals and instrumental stems (and optionally de-reverb vocals)."""
        from audio_separator.separator import Separator

        output_dir.mkdir(parents=True, exist_ok=True)
        self.uvr_assets_dir.mkdir(parents=True, exist_ok=True)

        with self._lock:
            separator = Separator(
                model_file_dir=str(self.uvr_assets_dir),
                output_dir=str(output_dir),
                output_format="WAV",
                use_autocast=self.use_autocast,
            )
            separator.load_model(model_filename=model_filename)
            output_files = separator.separate(str(input_audio))

            vocals_path: Path | None = None
            inst_path: Path | None = None
            for fname in output_files:
                full = Path(fname) if Path(fname).is_absolute() else output_dir / fname
                lower = full.name.lower()
                if "vocal" in lower and "no_vocal" not in lower:
                    vocals_path = full
                elif "instrumental" in lower or "no_vocal" in lower or "other" in lower:
                    inst_path = full

            if vocals_path is None or inst_path is None:
                resolved = [
                    Path(f) if Path(f).is_absolute() else output_dir / f for f in output_files
                ]
                if len(resolved) >= 2:
                    vocals_path = vocals_path or resolved[0]
                    inst_path = inst_path or resolved[1]
                else:
                    raise RuntimeError(f"Unexpected audio-separator outputs: {output_files}")

            if de_reverb:
                try:
                    logger.info("Applying DeReverb pass (%s)...", DEFAULT_DEREVERB_MODEL)
                    dereverb_dir = output_dir / "dereverb"
                    dereverb_dir.mkdir(parents=True, exist_ok=True)
                    sep_rev = Separator(
                        model_file_dir=str(self.uvr_assets_dir),
                        output_dir=str(dereverb_dir),
                        output_format="WAV",
                        use_autocast=self.use_autocast,
                    )
                    sep_rev.load_model(model_filename=DEFAULT_DEREVERB_MODEL)
                    rev_files = sep_rev.separate(str(vocals_path))
                    for fname in rev_files:
                        full = Path(fname) if Path(fname).is_absolute() else dereverb_dir / fname
                        if "no_reverb" in full.name.lower() or "no_echo" in full.name.lower():
                            vocals_path = full
                            break
                except Exception as exc:
                    logger.warning("DeReverb failed, keeping raw vocals: %s", exc)

            return SeparationResult(vocals=vocals_path, instrumental=inst_path)
