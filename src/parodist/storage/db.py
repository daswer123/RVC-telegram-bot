from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import aiosqlite


@dataclass(frozen=True)
class VoiceReference:
    id: int
    user_id: int
    name: str
    file_path: Path
    duration_sec: float


@dataclass
class EffectSettings:
    highpass_on: bool = False
    highpass_cutoff: float = 80.0
    lowpass_on: bool = False
    lowpass_cutoff: float = 12000.0
    noise_gate_on: bool = False
    noise_gate_threshold: float = -40.0
    compressor_on: bool = False
    compressor_threshold: float = -18.0
    compressor_ratio: float = 4.0
    reverb_on: bool = False
    reverb_room_size: float = 0.35
    reverb_wet_level: float = 0.25
    delay_on: bool = False
    delay_seconds: float = 0.35
    delay_mix: float = 0.25
    chorus_on: bool = False
    chorus_rate: float = 1.0
    chorus_depth: float = 0.25
    pitch_shift_on: bool = False
    pitch_shift_semitones: float = 0.0

    def any_enabled(self) -> bool:
        return any(
            (
                self.highpass_on,
                self.lowpass_on,
                self.noise_gate_on,
                self.compressor_on,
                self.reverb_on,
                self.delay_on,
                self.chorus_on,
                self.pitch_shift_on,
            )
        )


@dataclass
class UserSettings:
    # Active voice conversion engine: "rvc" or "seed_vc"
    engine: str = "rvc"

    # Selected RVC character ID ("Category/CharName")
    character_id: str | None = None

    # Selected Seed-VC zero-shot reference ID
    reference_id: int | None = None

    # RVC parameters
    pitch: int = 0
    f0_method: str = "rmvpe"  # rmvpe | harvest | crepe | pm
    crepe_hop_length: int = 128
    index_rate: float = 0.65
    filter_radius: int = 3
    rms_mix_rate: float = 0.25
    protect: float = 0.33
    f0_min: float = 50.0
    f0_max: float = 1100.0
    autotune: bool = False

    # Seed-VC parameters (44.1 kHz singing & zero-shot VC)
    seed_diffusion_steps: int = 30  # 15 (fast) | 30 (balanced) | 50 (studio)
    seed_cfg_rate: float = 0.7
    seed_auto_f0_adjust: bool = True
    seed_semi_tone_shift: int = 0

    # Output format for voice messages: "voice" (ogg/opus) or "audio" (mp3)
    output_format: str = "voice"
    speech_speed: float = 1.0

    # Silero TTS settings
    silero_speaker: str = "baya"
    silero_language: str = "ru"

    # AI Cover / Separation settings
    cover_mode: bool = False
    vocal_volume_db: float = 0.0
    instrumental_volume_db: float = 0.0
    de_reverb: bool = False

    # Post-processing effects
    effects: EffectSettings = field(default_factory=EffectSettings)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UserSettings:
        effects_raw = data.get("effects") or {}
        known_effect_fields = EffectSettings.__dataclass_fields__
        effects = EffectSettings(
            **{k: v for k, v in effects_raw.items() if k in known_effect_fields}
        )
        known_fields = cls.__dataclass_fields__
        kwargs = {k: v for k, v in data.items() if k in known_fields and k != "effects"}
        return cls(effects=effects, **kwargs)


class Database:
    """Lightweight async SQLite storage for user settings, presets, and Seed-VC references."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._conn: aiosqlite.Connection | None = None

    async def init(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self._db_path)
        await self._conn.execute("PRAGMA journal_mode=WAL;")
        await self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_settings (
                user_id INTEGER PRIMARY KEY,
                settings_json TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        await self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS user_presets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                settings_json TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, name)
            )
            """
        )
        await self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS voice_references (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                file_path TEXT NOT NULL,
                duration_sec REAL NOT NULL DEFAULT 0.0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(user_id, name)
            )
            """
        )
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database is not initialized. Call await db.init() first.")
        return self._conn

    async def get_settings(self, user_id: int) -> UserSettings:
        async with self.conn.execute(
            "SELECT settings_json FROM user_settings WHERE user_id = ?", (user_id,)
        ) as cursor:
            row = await cursor.fetchone()
        if not row:
            return UserSettings()
        try:
            return UserSettings.from_dict(json.loads(row[0]))
        except Exception:
            return UserSettings()

    async def save_settings(self, user_id: int, settings: UserSettings) -> None:
        payload = json.dumps(settings.to_dict(), ensure_ascii=False)
        await self.conn.execute(
            """
            INSERT INTO user_settings (user_id, settings_json, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id) DO UPDATE SET
                settings_json = excluded.settings_json,
                updated_at = CURRENT_TIMESTAMP
            """,
            (user_id, payload),
        )
        await self.conn.commit()

    async def reset_settings(self, user_id: int) -> UserSettings:
        fresh = UserSettings()
        await self.save_settings(user_id, fresh)
        return fresh

    # --- Presets ---

    async def save_preset(self, user_id: int, name: str, settings: UserSettings) -> None:
        payload = json.dumps(settings.to_dict(), ensure_ascii=False)
        await self.conn.execute(
            """
            INSERT INTO user_presets (user_id, name, settings_json)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, name) DO UPDATE SET
                settings_json = excluded.settings_json
            """,
            (user_id, name.strip(), payload),
        )
        await self.conn.commit()

    async def list_presets(self, user_id: int) -> list[str]:
        async with self.conn.execute(
            "SELECT name FROM user_presets WHERE user_id = ? ORDER BY name ASC", (user_id,)
        ) as cursor:
            rows = await cursor.fetchall()
        return [row[0] for row in rows]

    async def load_preset(self, user_id: int, name: str) -> UserSettings | None:
        async with self.conn.execute(
            "SELECT settings_json FROM user_presets WHERE user_id = ? AND name = ?",
            (user_id, name),
        ) as cursor:
            row = await cursor.fetchone()
        if not row:
            return None
        settings = UserSettings.from_dict(json.loads(row[0]))
        await self.save_settings(user_id, settings)
        return settings

    async def delete_preset(self, user_id: int, name: str) -> bool:
        cursor = await self.conn.execute(
            "DELETE FROM user_presets WHERE user_id = ? AND name = ?",
            (user_id, name),
        )
        await self.conn.commit()
        return cursor.rowcount > 0

    # --- Seed-VC Voice References ---

    async def add_reference(
        self, user_id: int, name: str, file_path: Path, duration_sec: float
    ) -> VoiceReference:
        clean_name = name.strip()[:40]
        await self.conn.execute(
            """
            INSERT INTO voice_references (user_id, name, file_path, duration_sec)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, name) DO UPDATE SET
                file_path = excluded.file_path,
                duration_sec = excluded.duration_sec
            """,
            (user_id, clean_name, str(file_path), float(duration_sec)),
        )
        await self.conn.commit()
        async with self.conn.execute(
            "SELECT id, user_id, name, file_path, duration_sec FROM voice_references WHERE user_id = ? AND name = ?",
            (user_id, clean_name),
        ) as cursor:
            row = await cursor.fetchone()
        assert row is not None
        return VoiceReference(
            id=int(row[0]),
            user_id=int(row[1]),
            name=str(row[2]),
            file_path=Path(row[3]),
            duration_sec=float(row[4]),
        )

    async def list_references(self, user_id: int) -> list[VoiceReference]:
        async with self.conn.execute(
            "SELECT id, user_id, name, file_path, duration_sec FROM voice_references WHERE user_id = ? ORDER BY id DESC",
            (user_id,),
        ) as cursor:
            rows = await cursor.fetchall()
        return [
            VoiceReference(
                id=int(r[0]),
                user_id=int(r[1]),
                name=str(r[2]),
                file_path=Path(r[3]),
                duration_sec=float(r[4]),
            )
            for r in rows
        ]

    async def get_reference(self, user_id: int, ref_id: int | None) -> VoiceReference | None:
        if ref_id is None:
            return None
        async with self.conn.execute(
            "SELECT id, user_id, name, file_path, duration_sec FROM voice_references WHERE user_id = ? AND id = ?",
            (user_id, ref_id),
        ) as cursor:
            row = await cursor.fetchone()
        if not row:
            return None
        return VoiceReference(
            id=int(row[0]),
            user_id=int(row[1]),
            name=str(row[2]),
            file_path=Path(row[3]),
            duration_sec=float(row[4]),
        )

    async def delete_reference(self, user_id: int, ref_id: int) -> Path | None:
        ref = await self.get_reference(user_id, ref_id)
        if ref is None:
            return None
        await self.conn.execute(
            "DELETE FROM voice_references WHERE user_id = ? AND id = ?",
            (user_id, ref_id),
        )
        await self.conn.commit()
        return ref.file_path
