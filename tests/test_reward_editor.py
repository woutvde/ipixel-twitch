import pytest

from ipixel_twitch.config.models import ActionConfig, ActionType, RewardMapping


def _load_editor_class():
    pytest.importorskip("PIL")
    pytest.importorskip("pystray")
    pytest.importorskip("customtkinter")
    pytest.importorskip("pypixelcolor")
    module = pytest.importorskip("ipixel_twitch.gui.windows.reward_editor")
    return module.RewardEditorDialog


class FakeVar:
    def __init__(self, value=None):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


class FakeEntry:
    def __init__(self, value=""):
        self.value = value

    def get(self):
        return self.value

    def delete(self, start, end):
        self.value = ""

    def insert(self, index, value):
        self.value = value


class FakeLabel:
    def __init__(self):
        self.text = ""
        self.packed = False

    def configure(self, *, text):
        self.text = text

    def winfo_manager(self):
        return self.packed

    def pack(self, **kwargs):
        self.packed = True


def _make_window(editor):
    class FakeWindow:
        _show_error = editor._show_error
        _on_save = editor._on_save
        _load_reward = editor._load_reward

    window = FakeWindow()
    window.entry_name = FakeEntry("Reward")
    window.entry_id = FakeEntry("r1")
    window.entry_cooldown = FakeEntry("0")
    window.var_require_message = FakeVar(False)
    window.var_enabled = FakeVar(True)
    window.error_label = FakeLabel()
    window._action_rows = []
    window.saved = []
    window.on_save = window.saved.append
    window.destroyed = False
    window.destroy = lambda: setattr(window, "destroyed", True)
    return window


def test_missing_reward_id_shows_error_and_does_not_save():
    editor = _load_editor_class()
    window = _make_window(editor)
    window.entry_id = FakeEntry("")

    window._on_save()

    assert "Reward ID is required" in window.error_label.text
    assert window.saved == []
    assert window.destroyed is False


def test_invalid_params_show_error_and_do_not_save():
    editor = _load_editor_class()
    window = _make_window(editor)
    window._action_rows = [
        {
            "type_var": FakeVar(ActionType.SEND_TEXT.value),
            "params_entry": FakeEntry("{"),
            "duration_entry": FakeEntry(""),
        }
    ]

    window._on_save()

    assert "valid JSON" in window.error_label.text
    assert window.saved == []
    assert window.destroyed is False


def test_valid_reward_is_saved_with_typed_values():
    editor = _load_editor_class()
    window = _make_window(editor)
    window.entry_cooldown = FakeEntry("1.5")
    window.var_require_message = FakeVar(True)
    window.var_enabled = FakeVar(False)
    window._action_rows = [
        {
            "type_var": FakeVar(ActionType.SEND_TEXT.value),
            "params_entry": FakeEntry('{"text": "Hello"}'),
            "duration_entry": FakeEntry("2.5"),
        }
    ]

    window._on_save()

    reward = window.saved[0]
    assert reward.cooldown_seconds == 1.5
    assert reward.require_message is True
    assert reward.enabled is False
    assert reward.actions[0].params == {"text": "Hello"}
    assert reward.actions[0].duration_seconds == 2.5
    assert window.destroyed is True


def test_load_reward_preserves_action_duration():
    editor = _load_editor_class()
    window = _make_window(editor)
    duration_entry = FakeEntry()
    window._add_action_row = lambda action_type, params: window._action_rows.append(
        {"duration_entry": duration_entry}
    )
    reward = RewardMapping(
        reward_id="r1",
        reward_name="Reward",
        actions=[
            ActionConfig(
                type=ActionType.EFFECT_FLASH,
                params={"count": 2},
                duration_seconds=3.0,
            )
        ],
    )

    window._load_reward(reward)

    assert duration_entry.value == "3.0"
