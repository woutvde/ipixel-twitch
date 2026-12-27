import sys
import types

import ipixel_twitch.config.store as config_store_module
from ipixel_twitch.__main__ import _cmd_rewards, _cmd_test, _parse_param_value
from ipixel_twitch.config.models import AppConfig, TwitchConfig


def test_parse_param_value_supports_json_and_plain_text():
    assert _parse_param_value("2") == 2
    assert _parse_param_value("0.25") == 0.25
    assert _parse_param_value("false") is False
    assert _parse_param_value("FF0000") == "FF0000"
    assert _parse_param_value("Hello!") == "Hello!"


async def test_test_command_rejects_malformed_params(capsys):
    assert await _cmd_test("clear", ["missing-separator"]) == 1
    assert await _cmd_test("clear", ["=value"]) == 1
    assert "Invalid parameter" in capsys.readouterr().out


async def test_test_command_executes_action_and_uses_config_db(monkeypatch):
    stores = []
    panels = []
    executions = []

    class FakeStore:
        def __init__(self, db_path=None):
            self.db_path = db_path
            stores.append(self)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            pass

        async def load_config(self):
            return AppConfig()

    class FakePanel:
        def __init__(self, config):
            self.config = config
            self.disconnected = False
            panels.append(self)

        async def connect(self):
            return True

        async def disconnect(self):
            self.disconnected = True

    class FakeExecutor:
        def __init__(self, panel):
            self.panel = panel

        async def execute(self, action, *, username="", message=""):
            executions.append((action, username, message))

    controller_module = types.ModuleType("ipixel_twitch.panel.controller")
    controller_module.PanelController = FakePanel
    actions_module = types.ModuleType("ipixel_twitch.panel.actions")
    actions_module.ActionExecutor = FakeExecutor
    monkeypatch.setitem(sys.modules, controller_module.__name__, controller_module)
    monkeypatch.setitem(sys.modules, actions_module.__name__, actions_module)
    monkeypatch.setattr(config_store_module, "ConfigStore", FakeStore)

    result = await _cmd_test(
        "effect_rainbow", ["cycles=2", "delay=0.25"], db_path="custom.db"
    )

    assert result == 0
    assert stores[0].db_path == "custom.db"
    assert panels[0].disconnected is True
    action, username, message = executions[0]
    assert action.params == {"cycles": 2, "delay": 0.25}
    assert username == "test"
    assert message == ""


async def test_test_command_disconnects_after_action_failure(monkeypatch):
    panels = []

    class FakeStore:
        def __init__(self, db_path=None):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            pass

        async def load_config(self):
            return AppConfig()

    class FakePanel:
        def __init__(self, config):
            self.disconnected = False
            panels.append(self)

        async def connect(self):
            return True

        async def disconnect(self):
            self.disconnected = True

    class FakeExecutor:
        def __init__(self, panel):
            pass

        async def execute(self, action, *, username="", message=""):
            raise RuntimeError("panel error")

    controller_module = types.ModuleType("ipixel_twitch.panel.controller")
    controller_module.PanelController = FakePanel
    actions_module = types.ModuleType("ipixel_twitch.panel.actions")
    actions_module.ActionExecutor = FakeExecutor
    monkeypatch.setitem(sys.modules, controller_module.__name__, controller_module)
    monkeypatch.setitem(sys.modules, actions_module.__name__, actions_module)
    monkeypatch.setattr(config_store_module, "ConfigStore", FakeStore)

    result = await _cmd_test("clear", [])

    assert result == 1
    assert panels[0].disconnected is True


async def test_rewards_command_uses_config_db(monkeypatch):
    stores = []

    class FakeStore:
        def __init__(self, db_path=None):
            self.db_path = db_path
            stores.append(self)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            pass

        async def load_config(self):
            return AppConfig(
                twitch=TwitchConfig(channel_name="channel", bot_token="token")
            )

    class FakeBot:
        def __init__(self, config, on_redemption):
            pass

        async def list_rewards(self):
            return [
                {"id": "r1", "title": "Reward", "is_enabled": True, "cost": 100}
            ]

    bot_module = types.ModuleType("ipixel_twitch.twitch.bot")
    bot_module.TwitchBot = FakeBot
    monkeypatch.setitem(sys.modules, bot_module.__name__, bot_module)
    monkeypatch.setattr(config_store_module, "ConfigStore", FakeStore)

    result = await _cmd_rewards(db_path="custom.db")

    assert result == 0
    assert stores[0].db_path == "custom.db"
