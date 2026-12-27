from types import SimpleNamespace

import pytest

import ipixel_twitch.panel.controller as controller_module
from ipixel_twitch.config.models import PanelConfig
from ipixel_twitch.panel.controller import PanelController


class FakeClient:
    fail_connect = False
    instances = []

    def __init__(self, address, write_with_response=True):
        self.address = address
        self.write_with_response = write_with_response
        self.disconnected = False
        type(self).instances.append(self)

    async def connect(self):
        if self.fail_connect:
            raise OSError("connect failed")
        return SimpleNamespace(width=32, height=16)

    async def disconnect(self):
        self.disconnected = True

    async def set_brightness(self, level):
        pass

    async def send_text(self, text, **kwargs):
        raise OSError("command failed")


async def test_scan_error_returns_false_for_retry(monkeypatch):
    async def fail_scan(**kwargs):
        raise OSError("scan failed")

    monkeypatch.setattr(controller_module, "scan_devices", fail_scan)
    statuses = []
    panel = PanelController(
        PanelConfig(device_address=""), on_status_change=statuses.append
    )

    assert await panel.connect() is False
    assert statuses[-1] == "scan error: scan failed"


async def test_failed_connect_disconnects_client(monkeypatch):
    FakeClient.fail_connect = True
    FakeClient.instances = []
    monkeypatch.setattr(controller_module, "AsyncClient", FakeClient)
    panel = PanelController(PanelConfig(device_address="address"))

    with pytest.raises(OSError, match="connect failed"):
        await panel._do_connect("address")

    assert FakeClient.instances[0].disconnected is True
    assert panel._client is None
    assert panel.connected is False


async def test_failed_command_disconnects_client(monkeypatch):
    FakeClient.fail_connect = False
    FakeClient.instances = []
    monkeypatch.setattr(controller_module, "AsyncClient", FakeClient)
    panel = PanelController(PanelConfig(device_address="address"))
    client = FakeClient("address")
    panel._client = client
    panel._connected = True

    with pytest.raises(OSError, match="command failed"):
        await panel.send_text("Hello")

    assert client.disconnected is True
    assert panel._client is None
    assert panel.connected is False
