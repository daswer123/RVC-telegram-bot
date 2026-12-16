from aiogram import Router

from . import characters, media, seed_vc, settings, start, tools, tts


def build_root_router() -> Router:
    root = Router(name="root")
    root.include_router(start.router)
    root.include_router(seed_vc.router)
    root.include_router(characters.router)
    root.include_router(settings.router)
    root.include_router(tts.router)
    root.include_router(tools.router)
    # Media router goes last so FSM text/media handlers take precedence
    root.include_router(media.router)
    return root
