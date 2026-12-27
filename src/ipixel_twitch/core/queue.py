"""Rate-limited action queue for panel commands.

Serializes panel actions through a single worker to avoid
overwhelming the BLE connection, with configurable global rate limiting.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import math
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(order=True)
class QueuedAction:
    """A single action waiting in the queue."""

    priority: int
    sequence: int
    coro_factory: Callable[[], Awaitable[Any]] = field(compare=False)
    description: str = field(default="", compare=False)
    username: str = field(default="", compare=False)
    created_at: float = field(default_factory=time.monotonic, compare=False)


class ActionQueue:
    """Priority queue that executes panel actions serially with rate limiting.

    Actions are executed one at a time in priority order (lower number =
    higher priority). A minimum interval between action starts is enforced.
    """

    def __init__(
        self,
        *,
        global_cooldown: float = 2.0,
        max_size: int = 50,
        on_action_start: Callable[[QueuedAction], None] | None = None,
        on_action_done: Callable[[QueuedAction, Exception | None], None] | None = None,
    ) -> None:
        self._validate_settings(global_cooldown, max_size)
        self.global_cooldown = global_cooldown
        self.max_size = max_size
        self._queue: asyncio.PriorityQueue[QueuedAction] = asyncio.PriorityQueue()
        self._worker_task: asyncio.Task[None] | None = None
        self._running = False
        self._sequence = 0
        self._last_action_time = 0.0
        self._on_action_start = on_action_start or (lambda _: None)
        self._on_action_done = on_action_done or (lambda _, __: None)
        self._lock = asyncio.Lock()

    @staticmethod
    def _validate_settings(global_cooldown: float, max_size: int) -> None:
        if not math.isfinite(global_cooldown) or global_cooldown < 0:
            raise ValueError("global_cooldown must be a non-negative finite number")
        if max_size <= 0:
            raise ValueError("max_size must be greater than zero")

    def update_settings(self, *, global_cooldown: float, max_size: int) -> None:
        """Apply hot-reloaded rate-limit and capacity settings."""
        self._validate_settings(global_cooldown, max_size)
        self.global_cooldown = global_cooldown
        self.max_size = max_size

    @property
    def running(self) -> bool:
        return self._running

    @property
    def size(self) -> int:
        return self._queue.qsize()

    async def start(self) -> None:
        """Start the queue worker."""
        if self._running:
            return
        self._running = True
        self._worker_task = asyncio.create_task(self._worker())
        logger.info("Action queue started (cooldown=%.1fs)", self.global_cooldown)

    async def stop(self) -> None:
        """Stop the queue worker, cancelling pending actions."""
        self._running = False
        if self._worker_task:
            self._worker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._worker_task
            self._worker_task = None
        # Drain the queue
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except asyncio.QueueEmpty:
                break
        logger.info("Action queue stopped")

    async def enqueue(
        self,
        coro_factory: Callable[[], Awaitable[Any]],
        *,
        description: str = "",
        username: str = "",
        priority: int = 10,
    ) -> bool:
        """Add an action to the queue.

        Returns True if enqueued, False if the queue is full.
        """
        async with self._lock:
            if self._queue.qsize() >= self.max_size:
                logger.warning("Action queue full, dropping: %s", description)
                return False
            self._sequence += 1
            action = QueuedAction(
                priority=priority,
                sequence=self._sequence,
                coro_factory=coro_factory,
                description=description,
                username=username,
            )
            self._queue.put_nowait(action)
            logger.debug(
                "Enqueued: %s (user=%s, prio=%d, qsize=%d)",
                description,
                username,
                priority,
                self._queue.qsize(),
            )
            return True

    async def _worker(self) -> None:
        """Main worker loop: processes actions from the queue."""
        while self._running:
            try:
                action = await asyncio.wait_for(self._queue.get(), timeout=1.0)
            except TimeoutError:
                continue
            except asyncio.CancelledError:
                break

            # Enforce global cooldown
            elapsed = time.monotonic() - self._last_action_time
            if elapsed < self.global_cooldown:
                wait = self.global_cooldown - elapsed
                logger.debug("Rate limiting: waiting %.2fs", wait)
                await asyncio.sleep(wait)

            self._last_action_time = time.monotonic()
            try:
                self._on_action_start(action)
            except Exception:
                logger.exception("Action start callback failed")

            error: Exception | None = None
            try:
                logger.info(
                    "Executing: %s (user=%s)", action.description, action.username
                )
                await action.coro_factory()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                error = e
                logger.error(
                    "Action failed: %s (user=%s): %s",
                    action.description,
                    action.username,
                    e,
                )
            finally:
                try:
                    self._on_action_done(action, error)
                except Exception:
                    logger.exception("Action completion callback failed")
                self._queue.task_done()
