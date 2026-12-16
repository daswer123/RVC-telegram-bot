from __future__ import annotations

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from parodist import __version__
from parodist.bot.context import AppContext
from parodist.bot.handlers import build_root_router
from parodist.bot.middlewares import AppContextMiddleware
from parodist.config import Settings
from parodist.engines.router import VoiceConversionRouter
from parodist.engines.rvc import RVCAdapter
from parodist.engines.seed_vc import SeedVCAdapter
from parodist.engines.separator import AudioSeparatorEngine
from parodist.engines.silero import SileroTTSEngine
from parodist.queue import JobQueue
from parodist.storage.db import Database
from parodist.storage.models_catalog import ModelsCatalog

logger = logging.getLogger(__name__)


async def _run_async() -> None:
    settings = Settings()
    logging.basicConfig(
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    )

    if not settings.bot_token:
        logger.error("BOT_TOKEN is not set. Copy .env.example to .env and fill in BOT_TOKEN.")
        sys.exit(1)

    settings.ensure_dirs()

    if settings.auto_bootstrap:
        from scripts.bootstrap import ensure_base_assets

        logger.info("AUTO_BOOTSTRAP=true — verifying base weights...")
        await asyncio.to_thread(
            ensure_base_assets,
            settings,
            include_uvr=True,
            include_en_tts=False,
            include_seed_vc=settings.enable_seed_vc,
        )

    device = settings.resolve_device()
    is_half = settings.resolve_is_half(device)
    logger.info(
        "Starting Mr. Parodist v%s on device=%s (is_half=%s, seed_vc=%s)",
        __version__,
        device,
        is_half,
        settings.enable_seed_vc,
    )

    db = Database(settings.db_path)
    await db.init()

    catalog = ModelsCatalog(settings.models_dir)
    logger.info(
        "Models catalog loaded: %d RVC voice models in %d categories",
        catalog.total_count,
        len(catalog.list_categories()),
    )

    rvc_adapter = RVCAdapter(settings.models_dir, device=device, is_half=is_half)
    seed_vc_adapter = (
        SeedVCAdapter(
            assets_dir=settings.seed_vc_assets_dir,
            device=device,
            is_half=is_half,
            model_preset=settings.seed_vc_model,
        )
        if settings.enable_seed_vc
        else None
    )

    app = AppContext(
        settings=settings,
        db=db,
        catalog=catalog,
        queue=JobQueue(
            max_concurrent=settings.max_concurrent_jobs,
            max_per_user=settings.max_user_queue,
        ),
        vc=VoiceConversionRouter(rvc=rvc_adapter, seed_vc=seed_vc_adapter),
        silero=SileroTTSEngine(settings.silero_assets_dir, default_ru_model=settings.silero_ru_model),
        separator=AudioSeparatorEngine(settings.uvr_assets_dir, use_autocast=is_half),
        resolved_device=device,
        resolved_is_half=is_half,
    )

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage())

    mw = AppContextMiddleware(app)
    dp.message.middleware(mw)
    dp.callback_query.middleware(mw)
    dp.include_router(build_root_router())

    await bot.set_my_commands(
        [
            BotCommand(command="menu", description="Главное меню"),
            BotCommand(command="separate", description="Разделить трек на вокал и минус"),
            BotCommand(command="reload", description="Обновить список RVC моделей"),
            BotCommand(command="status", description="Статус очереди, VRAM и устройства"),
            BotCommand(command="reset", description="Сбросить настройки"),
            BotCommand(command="help", description="Справка"),
        ]
    )

    try:
        logger.info("Bot polling started.")
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        app.vc.unload_all()
        await db.close()
        await bot.session.close()


def run() -> None:
    try:
        asyncio.run(_run_async())
    except (KeyboardInterrupt, SystemExit):
        pass


if __name__ == "__main__":
    run()
