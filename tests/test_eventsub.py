import asyncio
import sys
import types

import pytest

import ipixel_twitch.twitch.eventsub as eventsub_module
from ipixel_twitch.config.models import TwitchConfig
from ipixel_twitch.twitch.eventsub import TwitchEventSubClient, TwitchTokenManager


def _make_client():
    config = TwitchConfig(
        channel_name="channel",
        client_id="client",
        client_secret="secret",
        bot_token="oauth:token",
    )

    async def on_redemption(event):
        pass

    client = TwitchEventSubClient(
        config, TwitchTokenManager(config), on_redemption=on_redemption
    )
    client._broadcaster_id = "broadcaster"
    client._running = True
    return client


class FakeResponse:
    def __init__(self, status=200, data=None, text=""):
        self.status = status
        self.data = data if data is not None else {}
        self.content = text

    async def json(self):
        return self.data

    async def text(self):
        return self.content


class FakeRequest:
    def __init__(self, response):
        self.response = response

    async def __aenter__(self):
        return self.response

    async def __aexit__(self, *exc):
        pass


class FakeSession:
    response = FakeResponse()
    headers = None
    json_body = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        pass

    def get(self, url, *, headers, **kwargs):
        type(self).headers = headers
        return FakeRequest(self.response)

    def post(self, url, *, headers, json, **kwargs):
        type(self).headers = headers
        type(self).json_body = json
        return FakeRequest(self.response)


def _install_aiohttp(monkeypatch, response):
    FakeSession.response = response
    FakeSession.headers = None
    FakeSession.json_body = None
    module = types.ModuleType("aiohttp")
    module.ClientSession = FakeSession
    monkeypatch.setitem(sys.modules, "aiohttp", module)


class FakeWebSocket:
    def __init__(self, hang=False):
        self.hang = hang

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self.hang:
            await asyncio.Event().wait()
        raise StopAsyncIteration


def _mock_connect(monkeypatch, ws):
    calls = []

    class FakeConnect:
        async def __aenter__(self):
            return ws

        async def __aexit__(self, *exc):
            pass

    def connect(url, **kwargs):
        calls.append(url)
        return FakeConnect()

    monkeypatch.setattr(eventsub_module.websockets, "connect", connect)
    return calls


async def test_validate_token_normalizes_oauth_prefix(monkeypatch):
    _install_aiohttp(monkeypatch, FakeResponse(data={"client_id": "client"}))
    manager = TwitchTokenManager(TwitchConfig())

    result = await manager.validate_token("oauth: token ")

    assert result == {"client_id": "client"}
    assert FakeSession.headers["Authorization"] == "OAuth token"


async def test_reconnect_message_uses_supplied_url(monkeypatch):
    client = _make_client()
    ws = FakeWebSocket()
    calls = _mock_connect(monkeypatch, ws)
    url = "wss://eventsub.wss.twitch.tv/ws?reconnect=1"
    message = {
        "metadata": {"message_type": "session_reconnect"},
        "payload": {"session": {"reconnect_url": url}},
    }

    with pytest.raises(eventsub_module._ReconnectRequestedError):
        await client._handle_message(message, ws)
    await client._connect_and_listen()

    assert calls == [url]


async def test_keepalive_timeout_reconnects(monkeypatch):
    client = _make_client()
    client._keepalive_timeout = 0.01
    _mock_connect(monkeypatch, FakeWebSocket(hang=True))

    with pytest.raises(RuntimeError, match="keepalive timeout"):
        await asyncio.wait_for(client._connect_and_listen(), timeout=0.2)


async def test_reconnected_welcome_does_not_duplicate_subscription():
    client = _make_client()
    ws = FakeWebSocket()
    subscriptions = 0

    async def subscribe(ws):
        nonlocal subscriptions
        subscriptions += 1
        client._subscribed_session_id = client._session_id

    client._subscribe_channel_points = subscribe
    message = {
        "metadata": {"message_type": "session_welcome"},
        "payload": {
            "session": {"id": "session", "keepalive_timeout_seconds": 10}
        },
    }

    await client._handle_message(message, ws)
    await client._handle_message(message, ws)

    assert subscriptions == 1


async def test_subscription_failure_is_raised_and_token_is_normalized(monkeypatch):
    _install_aiohttp(monkeypatch, FakeResponse(status=401, text="denied"))
    client = _make_client()
    client._session_id = "session"

    with pytest.raises(RuntimeError, match="Subscription failed"):
        await client._subscribe_channel_points(FakeWebSocket())

    assert FakeSession.headers["Authorization"] == "Bearer token"
    assert client._subscribed_session_id is None


async def test_revocation_is_raised_for_reconnect():
    client = _make_client()
    message = {
        "metadata": {"message_type": "revocation"},
        "payload": {"subscription": {"type": "channel.points", "status": "revoked"}},
    }

    with pytest.raises(RuntimeError, match="subscription revoked"):
        await client._handle_message(message, FakeWebSocket())


async def test_start_is_idempotent():
    client = _make_client()
    client._running = False

    await client.start()
    task = client._reconnect_task
    await client.start()

    assert client._reconnect_task is task
    await client.stop()
