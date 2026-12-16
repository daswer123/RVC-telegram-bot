from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Literal

from parodist.engines.rvc import RVCAdapter
from parodist.engines.seed_vc import SeedVCAdapter

logger = logging.getLogger(__name__)

EngineName = Literal["rvc", "seed_vc"]


class VoiceConversionRouter:
    """Unified voice conversion router with mutually-exclusive VRAM management.

    Ensures RVC and Seed-VC never occupy GPU memory at the same time: switching
    engines automatically unloads the inactive model and clears CUDA cache.
    """

    def __init__(
        self,
        rvc: RVCAdapter,
        seed_vc: SeedVCAdapter | None = None,
    ) -> None:
        self.rvc = rvc
        self.seed_vc = seed_vc
        self._active: EngineName | None = None
        self._switch_lock = threading.Lock()

    @property
    def active_engine(self) -> EngineName | None:
        return self._active

    @property
    def seed_vc_enabled(self) -> bool:
        return self.seed_vc is not None

    def _activate(self, target: EngineName) -> None:
        with self._switch_lock:
            if self._active == target:
                return
            if target == "rvc" and self.seed_vc is not None and self.seed_vc.is_loaded:
                logger.info("Switching VRAM from Seed-VC -> RVC")
                self.seed_vc.unload()
            elif target == "seed_vc" and self.rvc.is_loaded:
                logger.info("Switching VRAM from RVC -> Seed-VC")
                self.rvc.unload()
            self._active = target

    def convert_rvc(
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
        self._activate("rvc")
        return self.rvc.convert(
            input_wav=input_wav,
            output_wav=output_wav,
            pth_path=pth_path,
            index_path=index_path,
            pitch=pitch,
            f0_method=f0_method,
            index_rate=index_rate,
            filter_radius=filter_radius,
            rms_mix_rate=rms_mix_rate,
            protect=protect,
        )

    def convert_seed_vc(
        self,
        input_wav: Path,
        output_wav: Path,
        reference_wav: Path,
        diffusion_steps: int = 30,
        cfg_rate: float = 0.7,
        auto_f0_adjust: bool = True,
        semi_tone_shift: int = 0,
    ) -> Path:
        if self.seed_vc is None:
            raise RuntimeError("Seed-VC отключён в конфигурации (ENABLE_SEED_VC=false).")
        self._activate("seed_vc")
        return self.seed_vc.convert(
            input_wav=input_wav,
            output_wav=output_wav,
            reference_wav=reference_wav,
            diffusion_steps=diffusion_steps,
            cfg_rate=cfg_rate,
            auto_f0_adjust=auto_f0_adjust,
            semi_tone_shift=semi_tone_shift,
        )

    def unload_all(self) -> None:
        with self._switch_lock:
            self.rvc.unload()
            if self.seed_vc is not None:
                self.seed_vc.unload()
            self._active = None
