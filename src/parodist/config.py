from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    bot_token: str = Field(default="", description="Telegram Bot API token from @BotFather")
    allowed_user_ids: list[int] = Field(default_factory=list)
    admin_user_ids: list[int] = Field(default_factory=list)

    device: Literal["auto", "cuda", "cpu"] = "auto"
    is_half: bool = True

    # Enable Seed-VC zero-shot voice & singing conversion engine alongside RVC
    enable_seed_vc: bool = True
    # "singing_44k" (recommended: 44.1 kHz F0-conditioned + BigVGAN) or "speech_22k"
    seed_vc_model: Literal["singing_44k", "speech_22k"] = "singing_44k"

    max_concurrent_jobs: int = Field(default=2, ge=1, le=16)
    max_user_queue: int = Field(default=3, ge=1, le=20)
    max_audio_duration_sec: int = Field(default=600, ge=10, le=3600)

    auto_bootstrap: bool = True

    models_dir: Path = Path("MODELS")
    assets_dir: Path = Path("assets")
    data_dir: Path = Path("data")
    temp_dir: Path = Path("/tmp/parodist")

    silero_ru_model: str = "v5_6_ru"
    silero_default_speaker: str = "baya"

    log_level: str = "INFO"

    @field_validator("allowed_user_ids", "admin_user_ids", mode="before")
    @classmethod
    def _parse_id_list(cls, value: object) -> list[int]:
        if value is None or value == "":
            return []
        if isinstance(value, int):
            return [value]
        if isinstance(value, str):
            return [int(item.strip()) for item in value.split(",") if item.strip()]
        if isinstance(value, (list, tuple, set)):
            return [int(item) for item in value]
        return []

    @property
    def db_path(self) -> Path:
        return self.data_dir / "parodist.db"

    @property
    def references_dir(self) -> Path:
        return self.data_dir / "references"

    @property
    def rvc_assets_dir(self) -> Path:
        return self.assets_dir / "rvc"

    @property
    def silero_assets_dir(self) -> Path:
        return self.assets_dir / "silero"

    @property
    def uvr_assets_dir(self) -> Path:
        return self.assets_dir / "uvr"

    @property
    def seed_vc_assets_dir(self) -> Path:
        return self.assets_dir / "seed_vc"

    def resolve_device(self) -> str:
        if self.device != "auto":
            return self.device
        try:
            import torch

            return "cuda:0" if torch.cuda.is_available() else "cpu"
        except Exception:
            return "cpu"

    def resolve_is_half(self, resolved_device: str) -> bool:
        return self.is_half and resolved_device.startswith("cuda")

    def ensure_dirs(self) -> None:
        for path in (
            self.models_dir,
            self.assets_dir,
            self.rvc_assets_dir,
            self.silero_assets_dir,
            self.uvr_assets_dir,
            self.seed_vc_assets_dir,
            self.data_dir,
            self.references_dir,
            self.temp_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)
