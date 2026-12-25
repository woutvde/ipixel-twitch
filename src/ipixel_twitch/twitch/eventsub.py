"""Twitch EventSub WebSocket client for channel point redemptions.

Uses Twitch's EventSub WebSocket transport, which is ideal for desktop
apps: no public URL, no port forwarding, works behind NAT.

Flow:
  1. Connect to wss://eventsub.wss.twitch.tv/ws
  2. Receive session_welcome with session_id
  3. Create subscription for channel.channel_points_custom_reward_redemption.add
  4. Listen for notification messages
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, Awaitable, Callable

import websockets
from websockets.asyncio.client import ClientConnection

from ..config.models import TwitchConfig
from ..core.router import RedemptionEvent

logger = logging.getLogger(__name__)

TWITCH_EVENTSUB_WS_URL = "wss://eventsub.wss.twitch.tv/ws"
TWITCH_TOKEN_URL = "https://id.twitch.tv/oauth2/token"
TWITCH_VALIDATE_URL = "https://id.twitch.tv/oauth2/validate"
TWITCH_API_URL = "https://api.twitch.tv/helix"

# Reconnect backoff
_INITIAL_BACKOFF = 1.0
_MAX_BACKOFF = 60.0


class TwitchTokenManager:
    """Manages Twitch OAuth tokens (app access + user access)."""

    def __init__(self, config: TwitchConfig) -> None:
        self.config = config
        self._app_token: str | None = None
        self._app_token_expires: float = 0

    async def get_app_token(self) -> str:
        """Get a client-credentials app access token, caching until expiry."""
        if self._app_token and time.time() < self._app_token_expires - 300:
            return self._app_token

        import aiohttp

        async with aiohttp.ClientSession() as session:
            async with session.post(
                TWITCH_TOKEN_URL,
                params={
                    "client_id": self.config.client_id,
                    "client_secret": self.config.client_secret,
                    "grant_type": "client_credentials",
                },
            ) as resp:
                if resp.status != 200:
                    text = await resp.text()
                    raise RuntimeError(f"Token request failed: {resp.status} {text}")
                data = await resp.json()
                self._app_token = data["access_token"]
                self._app_token_expires = time.time() + data.get("expires_in", 3600)
                logger.info("Obtained new app access token")
                return self._app_token

    async def validate_token(self, token: str) -> dict[str, Any] | None:
        """Validate a user token and return its info."""
        import aiohttp

        async with aiohttp.ClientSession() as session:
            async with session.get(
                TWITCH_VALIDATE_URL,
                headers={"Authorization": f"OAuth {token}"},
            ) as resp:
                if resp.status != 200:
                    return None
                return await resp.json()

    async def get_channel_id(self, channel_name: str) -> str | None:
        """Resolve a channel name to its Twitch user ID."""
        import aiohttp

        token = await self.get_app_token()
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{TWITCH_API_URL}/users",
                params={"login": channel_name},
                headers={
                    "Client-ID": self.config.client_id,
                    "Authorization": f"Bearer {token}",
                },
            ) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json()
                users = data.get("data", [])
                if users:
                    return users[0]["id"]
                return None

    async def get_channel_rewards(
        self, broadcaster_id: str
    ) -> list[dict[str, Any]]:
        """List custom channel point rewards for a broadcaster.

        Requires a user access token with channel:read:redemptions scope.
        """
        import aiohttp

        if not self.config.bot_token:
            return []
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{TWITCH_API_URL}/channel_points/custom_rewards",
                params={"broadcaster_id": broadcaster_id},
                headers={
                    "Client-ID": self.config.client_id,
                    "Authorization": f"Bearer {self.config.bot_token}",
                },
            ) as resp:
                if resp.status != 200:
                    logger.warning("Failed to list rewards: %s", resp.status)
                    return []
                data = await resp.json()
                return data.get("data", [])


class TwitchEventSubClient:
    """EventSub WebSocket client for channel point redemption events."""

    def __init__(
        self,
        config: TwitchConfig,
        token_manager: TwitchTokenManager,
        on_redemption: Callable[[RedemptionEvent], Awaitable[None]],
        on_status: Callable[[str], None] | None = None,
    ) -> None:
        self.config = config
        self.tokens = token_manager
        self.on_redemption = on_redemption
        self.on_status = on_status or (lambda _: None)
        self._ws: ClientConnection | None = None
        self._session_id: str | None = None
        self._running = False
        self._reconnect_task: asyncio.Task[None] | None = None
        self._keepalive_timeout = 30.0
        self._broadcaster_id: str | None = None

    def _set_status(self, status: str) -> None:
        logger.info("Twitch status: %s", status)
        self.on_status(status)

    async def start(self) -> None:
        """Start the EventSub client with auto-reconnect."""
        self._running = True
        self._reconnect_task = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        """Stop the EventSub client."""
        self._running = False
        if self._reconnect_task:
            self._reconnect_task.cancel()
            try:
                await self._reconnect_task
            except asyncio.CancelledError:
                pass
            self._reconnect_task = None
        if self._ws:
            await self._ws.close()
            self._ws = None
        self._set_status("disconnected")

    async def _run_loop(self) -> None:
        """Main connection loop with exponential backoff."""
        backoff = _INITIAL_BACKOFF
        while self._running:
            try:
                await self._connect_and_listen()
                backoff = _INITIAL_BACKOFF  # reset on clean disconnect
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.warning("EventSub connection error: %s", e)
                self._set_status(f"error: {e}")
            if self._running:
                self._set_status(f"reconnecting in {backoff:.0f}s...")
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, _MAX_BACKOFF)

    async def _connect_and_listen(self) -> None:
        """Connect to EventSub WebSocket and process messages."""
        self._set_status("connecting")

        # Resolve broadcaster ID
        if not self._broadcaster_id:
            self._broadcaster_id = await self.tokens.get_channel_id(
                self.config.channel_name
            )
            if not self._broadcaster_id:
                raise RuntimeError(
                    f"Channel '{self.config.channel_name}' not found"
                )
            logger.info(
                "Resolved channel %s -> ID %s",
                self.config.channel_name,
                self._broadcaster_id,
            )

        async with websockets.connect(
            TWITCH_EVENTSUB_WS_URL,
            ping_interval=20,
            ping_timeout=10,
        ) as ws:
            self._ws = ws
            self._set_status("connected (waiting for welcome)")

            async for raw_message in ws:
                if not self._running:
                    break
                try:
                    message = json.loads(raw_message)
                except json.JSONDecodeError:
                    logger.warning("Invalid JSON from EventSub: %s", raw_message)
                    continue

                await self._handle_message(message, ws)

    async def _handle_message(
        self, message: dict[str, Any], ws: ClientConnection
    ) -> None:
        """Handle a single EventSub WebSocket message."""
        metadata = message.get("metadata", {})
        msg_type = metadata.get("message_type", "")
        payload = message.get("payload", {})

        if msg_type == "session_welcome":
            self._session_id = payload.get("session", {}).get("id")
            keepalive = payload.get("session", {}).get("keepalive_timeout_seconds")
            if keepalive:
                self._keepalive_timeout = float(keepalive)
            logger.info("EventSub session welcome: %s", self._session_id)
            self._set_status("connected")
            # Create the subscription we care about
            await self._subscribe_channel_points(ws)

        elif msg_type == "session_keepalive":
            logger.debug("EventSub keepalive")

        elif msg_type == "notification":
            subscription = payload.get("subscription", {})
            sub_type = subscription.get("type", "")
            event = payload.get("event", {})
            if sub_type == "channel.channel_points_custom_reward_redemption.add":
                await self._handle_redemption(event)
            else:
                logger.debug("Unhandled notification type: %s", sub_type)

        elif msg_type == "session_reconnect":
            reconnect_url = payload.get("session", {}).get("reconnect_url")
            logger.info("EventSub requested reconnect to: %s", reconnect_url)
            self._set_status("reconnecting (server requested)")
            # The server will close this connection; our run loop handles reconnect

        elif msg_type == "revocation":
            subscription = payload.get("subscription", {})
            logger.warning(
                "EventSub subscription revoked: %s (%s)",
                subscription.get("type"),
                subscription.get("status"),
            )
            self._set_status("subscription revoked")

        else:
            logger.debug("Unhandled message type: %s", msg_type)

    async def _subscribe_channel_points(self, ws: ClientConnection) -> None:
        """Create the channel points redemption subscription."""
        if not self._session_id or not self._broadcaster_id:
            logger.error("Cannot subscribe: missing session_id or broadcaster_id")
            return

        # Determine which token to use.
        # Channel point redemptions require a user access token with
        # channel:read:redemptions scope, OR an app token if the bot is
        # an extension. For most setups, the broadcaster's user token is used.
        token = self.config.bot_token
        if not token:
            logger.error(
                "No bot_token configured. Channel point subscriptions require "
                "a user access token with 'channel:read:redemptions' scope."
            )
            self._set_status("error: missing token")
            return

        subscribe_message = {
            "type": "channel.channel_points_custom_reward_redemption.add",
            "version": "1",
            "condition": {
                "broadcaster_user_id": self._broadcaster_id,
            },
            "transport": {
                "method": "websocket",
                "session_id": self._session_id,
            },
        }

        import aiohttp

        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{TWITCH_API_URL}/eventsub/subscriptions",
                headers={
                    "Client-ID": self.config.client_id,
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
                json=subscribe_message,
            ) as resp:
                if resp.status in (200, 202):
                    data = await resp.json()
                    sub = data.get("data", [{}])[0]
                    logger.info(
                        "Subscribed to channel point redemptions: %s (%s)",
                        sub.get("id"),
                        sub.get("status"),
                    )
                    self._set_status("subscribed")
                else:
                    text = await resp.text()
                    logger.error(
                        "Subscription failed: %s %s", resp.status, text
                    )
                    self._set_status(f"subscribe failed: {resp.status}")

    async def _handle_redemption(self, event: dict[str, Any]) -> None:
        """Convert a raw EventSub redemption event and dispatch it."""
        user = event.get("user_name", "unknown")
        user_id = event.get("user_id", "")
        reward = event.get("reward", {})
        reward_id = reward.get("id", "")
        reward_name = reward.get("title", "Unknown Reward")
        user_input = event.get("user_input", "")

        redemption = RedemptionEvent(
            reward_id=reward_id,
            reward_name=reward_name,
            username=user,
            user_id=user_id,
            message=user_input,
        )
        logger.info(
            "Redemption: %s redeemed '%s' (input: %r)",
            user,
            reward_name,
            user_input,
        )
        await self.on_redemption(redemption)
