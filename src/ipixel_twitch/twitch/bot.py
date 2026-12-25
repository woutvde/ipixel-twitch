"""High-level Twitch bot wrapping the EventSub client."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from ..config.models import TwitchConfig
from ..core.router import RedemptionEvent
from .eventsub import TwitchEventSubClient, TwitchTokenManager

logger = logging.getLogger(__name__)


class TwitchBot:
    """High-level Twitch integration for channel point redemptions.

    Wraps the EventSub WebSocket client with token management
    and provides a clean start/stop interface for the engine.
    """

    def __init__(
        self,
        config: TwitchConfig,
        on_redemption: Callable[[RedemptionEvent], Awaitable[None]],
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        self.config = config
        self.on_redemption = on_redemption
        self.on_status = on_status or (lambda _: None)
        self._token_manager = TwitchTokenManager(config)
        self._client: TwitchEventSubClient | None = None

    async def start(self) -> None:
        """Start listening for channel point redemptions."""
        if not self.config.client_id:
            raise RuntimeError("Twitch client_id is required")
        if not self.config.channel_name:
            raise RuntimeError("Twitch channel_name is required")
        if not self.config.bot_token:
            raise RuntimeError(
                "Twitch bot_token (user access token with "
                "'channel:read:redemptions' scope) is required"
            )

        self._client = TwitchEventSubClient(
            config=self.config,
            token_manager=self._token_manager,
            on_redemption=self.on_redemption,
            on_status=self.on_status,
        )
        await self._client.start()
        logger.info("Twitch bot started for channel: %s", self.config.channel_name)

    async def stop(self) -> None:
        """Stop the Twitch bot."""
        if self._client:
            await self._client.stop()
            self._client = None
        logger.info("Twitch bot stopped")

    async def list_rewards(self) -> list[dict]:
        """List available channel point rewards for the configured channel."""
        broadcaster_id = await self._token_manager.get_channel_id(
            self.config.channel_name
        )
        if not broadcaster_id:
            return []
        return await self._token_manager.get_channel_rewards(broadcaster_id)

    async def validate_token(self) -> dict | None:
        """Validate the configured bot token."""
        if not self.config.bot_token:
            return None
        return await self._token_manager.validate_token(self.config.bot_token)
