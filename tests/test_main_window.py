from types import SimpleNamespace

import pytest

from ipixel_twitch.config.models import AppConfig, RewardMapping


def _load_dashboard_class():
    pytest.importorskip("PIL")
    pytest.importorskip("pystray")
    pytest.importorskip("customtkinter")
    pytest.importorskip("pypixelcolor")
    module = pytest.importorskip("ipixel_twitch.gui.windows.main_window")
    return module.DashboardWindow


class FakeVar:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value


class FakeEntry:
    def __init__(self, value):
        self.value = value

    def get(self):
        return self.value


def test_reward_enabled_state_is_copied_into_saved_config():
    dashboard = _load_dashboard_class()
    reward = RewardMapping(reward_id="r1", enabled=True)

    class FakeWindow:
        _sync_reward_enabled_states = dashboard._sync_reward_enabled_states
        _collect_config_from_fields = dashboard._collect_config_from_fields

    window = FakeWindow()
    window.engine = SimpleNamespace(config=AppConfig(rewards=[reward]))
    window._reward_rows = [{"reward": reward, "enabled_var": FakeVar(False)}]
    window.start_minimized_var = FakeVar(False)

    saved = window._collect_config_from_fields()

    assert saved.rewards[0].enabled is False
    assert saved.rewards[0] is not reward


def test_invalid_brightness_is_not_silently_ignored():
    dashboard = _load_dashboard_class()

    class FakeWindow:
        _sync_reward_enabled_states = dashboard._sync_reward_enabled_states
        _collect_config_from_fields = dashboard._collect_config_from_fields

    window = FakeWindow()
    window.engine = SimpleNamespace(config=AppConfig())
    window._reward_rows = []
    window.start_minimized_var = FakeVar(False)
    window.entry_panel_brightness = FakeEntry("invalid")

    with pytest.raises(ValueError, match="Default brightness"):
        window._collect_config_from_fields()


def test_remove_uses_selection_instead_of_enabled_state():
    dashboard = _load_dashboard_class()
    first = RewardMapping(reward_id="r1", reward_name="First", enabled=True)
    second = RewardMapping(reward_id="r2", reward_name="Second", enabled=False)

    class FakeFrame:
        destroyed = False

        def destroy(self):
            self.destroyed = True

    class FakeWindow:
        _on_remove_reward = dashboard._on_remove_reward

        def _log_msg(self, message):
            pass

    window = FakeWindow()
    window.engine = SimpleNamespace(config=AppConfig(rewards=[first, second]))
    first_frame = FakeFrame()
    second_frame = FakeFrame()
    window._reward_rows = [
        {
            "reward": first,
            "frame": first_frame,
            "enabled_var": FakeVar(True),
            "selected_var": FakeVar(False),
        },
        {
            "reward": second,
            "frame": second_frame,
            "enabled_var": FakeVar(False),
            "selected_var": FakeVar(True),
        },
    ]

    window._on_remove_reward()

    assert window.engine.config.rewards == [first]
    assert first_frame.destroyed is False
    assert second_frame.destroyed is True
