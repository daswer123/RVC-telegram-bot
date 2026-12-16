from __future__ import annotations

import logging
import threading
from pathlib import Path

import torch

logger = logging.getLogger(__name__)

# Valid f0 methods supported by rvc-python
SUPPORTED_F0_METHODS = {"rmvpe", "harvest", "crepe", "pm"}


def detect_rvc_version(pth_path: Path) -> str:
    """Detect whether an RVC checkpoint is v1 or v2 directly from its metadata."""
    try:
        ckpt = torch.load(str(pth_path), map_location="cpu", weights_only=False)
        version = str(ckpt.get("version", "v2")).lower()
        return "v1" if version == "v1" else "v2"
    except Exception as exc:
        logger.warning("Could not read version from %s (%s), defaulting to v2", pth_path.name, exc)
        return "v2"


class RVCEngine:
    """Clean, thread-safe RVC voice conversion adapter built on top of `rvc-python`."""

    def __init__(self, models_dir: Path, device: str, is_half: bool = True) -> None:
        self.models_dir = models_dir
        # rvc-python expects 'cuda:0' or 'cpu:0'
        if device == "cpu":
            self.device = "cpu:0"
        elif device == "cuda":
            self.device = "cuda:0"
        else:
            self.device = device
        self.is_half = is_half
        self._lock = threading.Lock()
        self._rvc = None
        self._loaded_pth: Path | None = None

    def _ensure_rvc(self):
        if self._rvc is None:
            from rvc_python.infer import RVCInference

            logger.info("Initializing rvc-python (device=%s)...", self.device)
            self._rvc = RVCInference(
                models_dir=str(self.models_dir),
                device=self.device,
            )
            if hasattr(self._rvc, "config"):
                self._rvc.config.is_half = self.is_half and self.device.startswith("cuda")
        return self._rvc

    def convert(
        self,
        input_wav: Path,
        output_wav: Path,
        pth_path: Path,
        index_path: Path | None = None,
        pitch: int = 0,
        f0_method: str = "rmvpe",
        index_rate: float = 0.65,
        filter_radius: int = 3,
        rms_mix_rate: float = 0.25,
        protect: float = 0.33,
    ) -> Path:
        """Synchronously convert input_wav to target RVC voice. Call via asyncio.to_thread."""
        method = f0_method if f0_method in SUPPORTED_F0_METHODS else "rmvpe"

        with self._lock:
            rvc = self._ensure_rvc()

            if self._loaded_pth != pth_path:
                version = detect_rvc_version(pth_path)
                logger.info("Loading RVC model %s (version=%s)", pth_path.name, version)
                rvc.load_model(
                    str(pth_path),
                    version=version,
                    index_path=str(index_path) if index_path and index_path.is_file() else "",
                )
                self._loaded_pth = pth_path

            rvc.set_params(
                f0up_key=int(pitch),
                f0method=method,
                index_rate=float(index_rate),
                filter_radius=int(filter_radius),
                rms_mix_rate=float(rms_mix_rate),
                protect=float(protect),
            )

            output_wav.parent.mkdir(parents=True, exist_ok=True)
            rvc.infer_file(str(input_wav), str(output_wav))
            return output_wav
