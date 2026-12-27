"""Router: maps Twitch redemptions to configured panel actions."""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field

from ..config.models import AppConfig
from .queue import ActionQueue

logger = logging.getLogger(__name__)


@dataclass
class RedemptionEvent:
    """A normalized channel point redemption event."""

    reward_id: str
    reward_name: str
    username: str
    user_id: str
    message: str = ""
    redeemed_at: float = field(default_factory=time.time)


class CooldownTracker:
    """Tracks per-user, per-reward cooldowns."""

    def __init__(self) -> None:
        self._last_triggered: dict[tuple[str, str], float] = {}

    @staticmethod
    def _key(reward_id: str, username: str, user_id: str) -> tuple[str, str]:
        return reward_id, user_id or username.lower()

    def check_and_update(
        self,
        reward_id: str,
        username: str,
        cooldown_seconds: float,
        *,
        user_id: str = "",
    ) -> bool:
        """Return True if the action is allowed, False if on cooldown."""
        if cooldown_seconds <= 0:
            return True
        key = self._key(reward_id, username, user_id)
        now = time.monotonic()
        last = self._last_triggered.get(key)
        if last is not None and now - last < cooldown_seconds:
            remaining = cooldown_seconds - (now - last)
            logger.debug(
                "Cooldown active for %s on %s (%.1fs remaining)",
                username,
                reward_id,
                remaining,
            )
            return False
        self._last_triggered[key] = now
        return True

    def clear(self, reward_id: str, username: str, *, user_id: str = "") -> None:
        """Clear one viewer's cooldown after no action could be queued."""
        self._last_triggered.pop(self._key(reward_id, username, user_id), None)

    def reset(self) -> None:
        """Clear all cooldowns."""
        self._last_triggered.clear()


class ActionRouter:
    """Routes redemption events to queued panel actions based on config."""

    def __init__(
        self,
        config: AppConfig,
        queue: ActionQueue,
        executor_factory: object,
    ) -> None:
        self.config = config
        self.queue = queue
        self._executor_factory = executor_factory
        self.cooldowns = CooldownTracker()
        self._redemption_lock = asyncio.Lock()

    def update_config(self, config: AppConfig) -> None:
        """Hot-reload configuration."""
        self.config = config
        logger.info("Router config updated (%d rewards)", len(config.rewards))

    async def handle_redemption(self, event: RedemptionEvent) -> bool:
        """Handle a redemption event. Returns True if actions were queued."""
        mapping = self.config.find_reward(event.reward_id)
        if mapping is None:
            logger.debug(
                "No mapping for reward %s (%s), ignoring",
                event.reward_id,
                event.reward_name,
            )
            return False

        if not mapping.enabled:
            logger.debug("Reward %s is disabled, ignoring", mapping.reward_name)
            return False

        if mapping.require_message and not event.message.strip():
            logger.debug(
                "Reward %s requires a message but none was provided",
                mapping.reward_name,
            )
            return False

        if not mapping.actions:
            logger.warning("Reward %s has no actions configured", mapping.reward_name)
            return False

        async with self._redemption_lock:
            if not self.cooldowns.check_and_update(
                event.reward_id,
                event.username,
                mapping.cooldown_seconds,
                user_id=event.user_id,
            ):
                logger.info(
                    "Cooldown: %s redeemed %s too quickly",
                    event.username,
                    mapping.reward_name,
                )
                return False

            queued = 0
            for action in mapping.actions:
                description = f"{mapping.reward_name}: {action.type.value}"

                async def _make_coro(action=action, event=event):  # type: ignore[no-untyped-def]
                    executor = self._executor_factory()  # type: ignore[operator]
                    await executor.execute(
                        action,
                        username=event.username,
                        message=event.message,
                    )

                ok = await self.queue.enqueue(
                    _make_coro,
                    description=description,
                    username=event.username,
                    priority=10,
                )
                if ok:
                    queued += 1

            if queued == 0:
                self.cooldowns.clear(
                    event.reward_id, event.username, user_id=event.user_id
                )

        logger.info(
            "Routed redemption: %s -> %s (%d action(s) queued)",
            event.username,
            mapping.reward_name,
            queued,
        )
        return queued > 0
