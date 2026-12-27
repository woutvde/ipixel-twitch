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
import contextlib
import json
import logging
import math
import time
from collections.abc import Awaitable, Callable
from typing import Any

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


class _ReconnectRequestedError(Exception):
    pass


def _normalize_user_token(token: str) -> str:
    stripped = token.strip()
    if stripped.lower().startswith("oauth:"):
        return stripped[6:].strip()
    return stripped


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

        async with aiohttp.ClientSession() as session, session.post(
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

        normalized_token = _normalize_user_token(token)
        if not normalized_token:
            return None
        async with aiohttp.ClientSession() as session, session.get(
            TWITCH_VALIDATE_URL,
            headers={"Authorization": f"OAuth {normalized_token}"},
        ) as resp:
            if resp.status != 200:
                return None
            return await resp.json()

    async def get_channel_id(self, channel_name: str) -> str | None:
        """Resolve a channel name to its Twitch user ID."""
        import aiohttp

        token = await self.get_app_token()
        async with aiohttp.ClientSession() as session, session.get(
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

        token = _normalize_user_token(self.config.bot_token)
        if not token:
            return []
        async with aiohttp.ClientSession() as session, session.get(
            f"{TWITCH_API_URL}/channel_points/custom_rewards",
            params={"broadcaster_id": broadcaster_id},
            headers={
                "Client-ID": self.config.client_id,
                "Authorization": f"Bearer {token}",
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
        self._subscribed_session_id: str | None = None
        self._reconnect_url: str | None = None
        self._running = False
        self._reconnect_task: asyncio.Task[None] | None = None
        self._keepalive_timeout = 30.0
        self._broadcaster_id: str | None = None

    def _set_status(self, status: str) -> None:
        logger.info("Twitch status: %s", status)
        self.on_status(status)

    async def start(self) -> None:
        """Start the EventSub client with auto-reconnect."""
        if self._running:
            return
        self._running = True
        self._reconnect_task = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        """Stop the EventSub client."""
        self._running = False
        if self._reconnect_task:
            self._reconnect_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._reconnect_task
            self._reconnect_task = None
        if self._ws:
            await self._ws.close()
            self._ws = None
        self._session_id = None
        self._subscribed_session_id = None
        self._reconnect_url = None
        self._set_status("disconnected")

    async def _run_loop(self) -> None:
        """Main connection loop with exponential backoff."""
        backoff = _INITIAL_BACKOFF
        while self._running:
            try:
                await self._connect_and_listen()
                backoff = _INITIAL_BACKOFF  # reset on clean disconnect
            except _ReconnectRequestedError:
                continue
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
        url = self._reconnect_url or TWITCH_EVENTSUB_WS_URL
        self._reconnect_url = None
        self._set_status("connecting")

        try:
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
                url,
                ping_interval=20,
                ping_timeout=10,
            ) as ws:
                self._ws = ws
                self._set_status("connected (waiting for welcome)")
                iterator = ws.__aiter__()

                while self._running:
                    try:
                        raw_message = await asyncio.wait_for(
                            anext(iterator), timeout=self._keepalive_timeout
                        )
                    except StopAsyncIteration:
                        break
                    except TimeoutError as e:
                        raise RuntimeError("EventSub keepalive timeout") from e

                    try:
                        message = json.loads(raw_message)
                    except json.JSONDecodeError:
                        logger.warning("Invalid JSON from EventSub: %s", raw_message)
                        continue
                    if not isinstance(message, dict):
                        logger.warning("Invalid EventSub message: expected an object")
                        continue

                    await self._handle_message(message, ws)
        finally:
            self._ws = None
            if self._reconnect_url is None:
                self._session_id = None
                self._subscribed_session_id = None

    async def _handle_message(
        self, message: dict[str, Any], ws: ClientConnection
    ) -> None:
        """Handle a single EventSub WebSocket message."""
        metadata = message.get("metadata", {})
        msg_type = metadata.get("message_type", "")
        payload = message.get("payload", {})

        if msg_type == "session_welcome":
            session = payload.get("session", {})
            session_id = session.get("id")
            if not session_id:
                raise RuntimeError("EventSub welcome did not include a session ID")
            subscription_active = self._subscribed_session_id == session_id
            self._session_id = session_id
            keepalive = session.get("keepalive_timeout_seconds")
            if keepalive is not None:
                self._keepalive_timeout = float(keepalive)
            if not math.isfinite(self._keepalive_timeout) or self._keepalive_timeout <= 0:
                raise RuntimeError("EventSub welcome included an invalid keepalive timeout")
            logger.info("EventSub session welcome: %s", self._session_id)
            if subscription_active:
                self._set_status("subscribed")
            else:
                self._set_status("connected")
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
            if not reconnect_url:
                raise RuntimeError("EventSub reconnect message did not include a URL")
            logger.info("EventSub requested reconnect")
            self._reconnect_url = reconnect_url
            self._set_status("reconnecting (server requested)")
            raise _ReconnectRequestedError()

        elif msg_type == "revocation":
            subscription = payload.get("subscription", {})
            logger.warning(
                "EventSub subscription revoked: %s (%s)",
                subscription.get("type"),
                subscription.get("status"),
            )
            self._set_status("subscription revoked")
            raise RuntimeError("EventSub subscription revoked")

        else:
            logger.debug("Unhandled message type: %s", msg_type)

    async def _subscribe_channel_points(self, ws: ClientConnection) -> None:
        """Create the channel points redemption subscription."""
        if not self._session_id or not self._broadcaster_id:
            raise RuntimeError("Cannot subscribe: missing session_id or broadcaster_id")

        token = _normalize_user_token(self.config.bot_token)
        if not token:
            self._set_status("error: missing token")
            raise RuntimeError(
                "Channel point subscriptions require a user access token with "
                "'channel:read:redemptions' scope."
            )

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

        async with aiohttp.ClientSession() as session, session.post(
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
                subscriptions = data.get("data", [])
                if not subscriptions:
                    raise RuntimeError("Subscription response did not include a subscription")
                sub = subscriptions[0]
                self._subscribed_session_id = self._session_id
                logger.info(
                    "Subscribed to channel point redemptions: %s (%s)",
                    sub.get("id"),
                    sub.get("status"),
                )
                self._set_status("subscribed")
            else:
                text = await resp.text()
                self._set_status(f"subscribe failed: {resp.status}")
                raise RuntimeError(f"Subscription failed: {resp.status} {text}")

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
