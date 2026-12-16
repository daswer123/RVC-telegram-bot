from __future__ import annotations

from dataclasses import dataclass

from parodist.config import Settings
from parodist.engines.rvc import RVCEngine
from parodist.engines.separator import AudioSeparatorEngine
from parodist.engines.silero import SileroTTSEngine
from parodist.queue import JobQueue
from parodist.storage.db import Database
from parodist.storage.models_catalog import ModelsCatalog


@dataclass
class AppContext:
    settings: Settings
    db: Database
    catalog: ModelsCatalog
    queue: JobQueue
    rvc: RVCEngine
    silero: SileroTTSEngine
    separator: AudioSeparatorEngine
    resolved_device: str
    resolved_is_half: bool
