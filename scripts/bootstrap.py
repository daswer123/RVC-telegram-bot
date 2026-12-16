#!/usr/bin/env python3
"""Bootstrap script for Mr. Parodist v2.0.

Downloads all required base weights:
- RVC base models (hubert_base.pt & rmvpe.pt) via `rvc-python`
- Silero TTS v5.6 RU (and optional v3_en)
- UVR5 vocal separation model (Kim_Vocal_2.onnx) for `audio-separator`
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

import httpx
from tqdm import tqdm

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR / "src") not in sys.path:
    sys.path.insert(0, str(ROOT_DIR / "src"))

from parodist.config import Settings  # noqa: E402
from parodist.engines.silero import SILERO_MODELS  # noqa: E402

logger = logging.getLogger("bootstrap")

DEFAULT_UVR_MODEL = "Kim_Vocal_2.onnx"


def download_file(url: str, dest: Path) -> None:
    """Download a file atomically with a progress bar."""
    if dest.is_file() and dest.stat().st_size > 0:
        logger.info("[OK] Already exists: %s", dest)
        return

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_suffix(dest.suffix + ".part")
    logger.info("[DL] Downloading %s -> %s", dest.name, dest)

    with httpx.stream("GET", url, follow_redirects=True, timeout=120.0) as resp:
        resp.raise_for_status()
        total = int(resp.headers.get("content-length", 0))
        with (
            open(tmp_path, "wb") as f,
            tqdm(
                total=total or None,
                unit="B",
                unit_scale=True,
                unit_divisor=1024,
                desc=dest.name,
            ) as pbar,
        ):
            for chunk in resp.iter_bytes(chunk_size=1024 * 256):
                f.write(chunk)
                pbar.update(len(chunk))

    tmp_path.replace(dest)
    logger.info("[OK] Saved %s", dest)


def ensure_rvc_base_models() -> None:
    """Download RVC base models (hubert_base.pt, rmvpe.pt) using rvc-python's built-in downloader."""
    import rvc_python
    from rvc_python.download_model import download_rvc_models

    lib_dir = os.path.dirname(os.path.abspath(rvc_python.__file__))
    logger.info("Ensuring RVC base models via rvc-python (%s)...", lib_dir)
    download_rvc_models(lib_dir)


def ensure_uvr_base_model(uvr_assets_dir: Path) -> None:
    """Download default UVR5 vocal separation model via audio-separator's built-in downloader."""
    target = uvr_assets_dir / DEFAULT_UVR_MODEL
    if target.is_file() and target.stat().st_size > 0:
        logger.info("[OK] Already exists: %s", target)
        return
    from audio_separator.separator import Separator

    uvr_assets_dir.mkdir(parents=True, exist_ok=True)
    logger.info("[DL] Downloading %s via audio-separator...", DEFAULT_UVR_MODEL)
    sep = Separator(model_file_dir=str(uvr_assets_dir))
    sep.download_model_files(DEFAULT_UVR_MODEL)
    logger.info("[OK] UVR5 model ready in %s", uvr_assets_dir)


def ensure_base_assets(
    settings: Settings,
    include_uvr: bool = True,
    include_en_tts: bool = False,
) -> None:
    """Ensure all base weights are present on disk."""
    settings.ensure_dirs()

    # 1. RVC base models (hubert_base.pt + rmvpe.pt via rvc-python)
    ensure_rvc_base_models()

    # 2. Silero TTS (v5.6 RU by default)
    ru_key = settings.silero_ru_model if settings.silero_ru_model in SILERO_MODELS else "v5_6_ru"
    ru_meta = SILERO_MODELS[ru_key]
    download_file(str(ru_meta["url"]), settings.silero_assets_dir / str(ru_meta["filename"]))

    if include_en_tts:
        en_meta = SILERO_MODELS["v3_en"]
        download_file(str(en_meta["url"]), settings.silero_assets_dir / str(en_meta["filename"]))

    # 3. UVR5 vocal/instrumental separation model via audio-separator
    if include_uvr:
        ensure_uvr_base_model(settings.uvr_assets_dir)


def main() -> None:
    parser = argparse.ArgumentParser(description="Mr. Parodist v2.0 bootstrap & model downloader")
    parser.add_argument("--skip-uvr", action="store_true", help="Skip downloading UVR5 Kim_Vocal_2.onnx")
    parser.add_argument("--with-en", action="store_true", help="Also download English Silero v3_en.pt")
    parser.add_argument("--check-only", action="store_true", help="Only report status without downloading")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)-7s | %(message)s")
    settings = Settings()

    if args.check_only:
        import rvc_python

        lib_dir = Path(rvc_python.__file__).resolve().parent
        targets = [
            lib_dir / "base_model" / "hubert_base.pt",
            lib_dir / "base_model" / "rmvpe.pt",
            settings.silero_assets_dir / f"{settings.silero_ru_model}.pt",
            settings.uvr_assets_dir / "Kim_Vocal_2.onnx",
        ]
        missing = 0
        for t in targets:
            ok = t.is_file() and t.stat().st_size > 0
            print(f"{'[OK]     ' if ok else '[MISSING]'} {t}")
            if not ok:
                missing += 1
        sys.exit(1 if missing else 0)

    ensure_base_assets(
        settings,
        include_uvr=not args.skip_uvr,
        include_en_tts=args.with_en,
    )
    logger.info("Bootstrap complete! Put your .pth voice models in %s and start the bot.", settings.models_dir)


if __name__ == "__main__":
    main()
