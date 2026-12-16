from __future__ import annotations

import asyncio
from collections import defaultdict
from contextlib import asynccontextmanager
from typing import AsyncIterator


class QueueLimitError(Exception):
    """Raised when a user exceeds the maximum number of queued/active tasks."""


class JobQueue:
    """Bounded async job queue with per-user concurrency cap."""

    def __init__(self, max_concurrent: int = 2, max_per_user: int = 3) -> None:
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._max_concurrent = max_concurrent
        self._max_per_user = max_per_user
        self._user_counts: dict[int, int] = defaultdict(int)
        self._active = 0
        self._waiting = 0
        self._lock = asyncio.Lock()

    @property
    def active_jobs(self) -> int:
        return self._active

    @property
    def waiting_jobs(self) -> int:
        return self._waiting

    def user_pending(self, user_id: int) -> int:
        return self._user_counts[user_id]

    @asynccontextmanager
    async def acquire(self, user_id: int) -> AsyncIterator[int]:
        """Acquire a processing slot. Yields 1-based queue position (0 if started immediately)."""
        async with self._lock:
            if self._user_counts[user_id] >= self._max_per_user:
                raise QueueLimitError(
                    f"Слишком много задач в очереди (максимум {self._max_per_user}). "
                    "Дождись завершения текущих."
                )
            self._user_counts[user_id] += 1
            position = self._waiting + 1 if self._active >= self._max_concurrent else 0
            if position > 0:
                self._waiting += 1

        acquired = False
        try:
            await self._semaphore.acquire()
            acquired = True
            async with self._lock:
                if position > 0:
                    self._waiting = max(0, self._waiting - 1)
                self._active += 1
            yield position
        finally:
            async with self._lock:
                if acquired:
                    self._active = max(0, self._active - 1)
                elif position > 0:
                    self._waiting = max(0, self._waiting - 1)
                self._user_counts[user_id] = max(0, self._user_counts[user_id] - 1)
                if self._user_counts[user_id] == 0:
                    self._user_counts.pop(user_id, None)
            if acquired:
                self._semaphore.release()
