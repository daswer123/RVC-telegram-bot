from __future__ import annotations

from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message, TelegramObject

from parodist.bot.context import AppContext


class AppContextMiddleware(BaseMiddleware):
    """Injects AppContext and enforces optional ALLOWED_USER_IDS whitelist."""

    def __init__(self, app: AppContext) -> None:
        self._app = app

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        allowed = self._app.settings.allowed_user_ids
        if allowed:
            user = getattr(event, "from_user", None)
            if user is not None and user.id not in allowed:
                if isinstance(event, Message):
                    await event.answer("⛔ Доступ к этому локальному боту ограничен владельцем.")
                elif isinstance(event, CallbackQuery):
                    await event.answer("⛔ Доступ ограничен.", show_alert=True)
                return None

        data["app"] = self._app
        return await handler(event, data)
