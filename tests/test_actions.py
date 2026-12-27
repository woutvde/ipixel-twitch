"""Tests for the action executor."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from ipixel_twitch.config.models import ActionConfig, ActionType
from ipixel_twitch.panel.actions import ActionExecutor


@pytest.fixture
def mock_panel():
    panel = MagicMock()
    panel.send_text = AsyncMock()
    panel.send_username = AsyncMock()
    panel.send_image = AsyncMock()
    panel.set_brightness = AsyncMock()
    panel.set_power = AsyncMock()
    panel.set_fun_mode = AsyncMock()
    panel.set_rhythm_mode = AsyncMock()
    panel.set_clock_mode = AsyncMock()
    panel.set_pixel = AsyncMock()
    panel.clear = AsyncMock()
    panel.show_slot = AsyncMock()
    panel.device_info = None
    return panel


class TestActionExecutor:
    async def test_send_text(self, mock_panel):
        executor = ActionExecutor(mock_panel)
        action = ActionConfig(
            type=ActionType.SEND_TEXT,
            params={"text": "Hello", "color": "FF0000"},
        )
        await executor.execute(action)
        mock_panel.send_text.assert_called_once_with("Hello", color="FF0000")

    async def test_send_username(self, mock_panel):
        executor = ActionExecutor(mock_panel)
        action = ActionConfig(type=ActionType.SEND_USERNAME, params={})
        await executor.execute(action, username="coolviewer")
        mock_panel.send_username.assert_called_once_with("coolviewer")

    async def test_send_username_no_username(self, mock_panel):
        executor = ActionExecutor(mock_panel)
        action = ActionConfig(type=ActionType.SEND_USERNAME, params={})
        await executor.execute(action, username="")
        mock_panel.send_username.assert_not_called()

    async def test_send_message_combines_user_and_message(self, mock_panel):
        executor = ActionExecutor(mock_panel)
        action = ActionConfig(type=ActionType.SEND_MESSAGE, params={})
        await executor.execute(action, username="viewer", message="Hello chat!")
        mock_panel.send_text.assert_called_once()
        call_args = mock_panel.send_text.call_args
        assert "viewer" in call_args[0][0]
        assert "Hello chat!" in call_args[0][0]

    async def test_set_brightness(self, mock_panel):
        executor = ActionExecutor(mock_panel)
        action = ActionConfig(
            type=ActionType.SET_BRIGHTNESS, params={"level": 75}
        )
        await executor.execute(action)
        mock_panel.set_brightness.assert_called_once_with(75)

    async def test_set_power(self, mock_panel):
        executor = ActionExecutor(mock_panel)
        action = ActionConfig(type=ActionType.SET_POWER, params={"on": True})
        await executor.execute(action)
        mock_panel.set_power.assert_called_once_with(True)

    async def test_clear(self, mock_panel):
        executor = ActionExecutor(mock_panel)
        action = ActionConfig(type=ActionType.CLEAR, params={})
        await executor.execute(action)
        mock_panel.clear.assert_called_once()

    async def test_template_substitution(self, mock_panel):
        executor = ActionExecutor(mock_panel)
        action = ActionConfig(
            type=ActionType.SEND_TEXT,
            params={"text": "Thanks {username}!", "color": "00FF00"},
        )
        await executor.execute(action, username="Bob")
        mock_panel.send_text.assert_called_once_with(
            "Thanks Bob!", color="00FF00"
        )

    async def test_set_pixel(self, mock_panel):
        executor = ActionExecutor(mock_panel)
        action = ActionConfig(
            type=ActionType.SET_PIXEL,
            params={"x": 5, "y": 10, "color": "FF0000"},
        )
        await executor.execute(action)
        mock_panel.set_pixel.assert_called_once_with(5, 10, "FF0000")

    async def test_show_slot(self, mock_panel):
        executor = ActionExecutor(mock_panel)
        action = ActionConfig(type=ActionType.SHOW_SLOT, params={"number": 3})
        await executor.execute(action)
        mock_panel.show_slot.assert_called_once_with(3)

    async def test_effect_panel_failure_propagates(self, mock_panel):
        mock_panel.send_text.side_effect = OSError("panel disconnected")
        executor = ActionExecutor(mock_panel)
        action = ActionConfig(
            type=ActionType.EFFECT_RAINBOW, params={"cycles": 1}
        )

        with pytest.raises(OSError, match="panel disconnected"):
            await executor.execute(action)

    async def test_firework_pixel_failure_propagates(self, mock_panel):
        mock_panel.set_pixel.side_effect = OSError("panel disconnected")
        executor = ActionExecutor(mock_panel)
        action = ActionConfig(
            type=ActionType.EFFECT_FIREWORK, params={"bursts": 1}
        )

        with pytest.raises(OSError, match="panel disconnected"):
            await executor.execute(action)

    async def test_unknown_action_raises(self, mock_panel):
        executor = ActionExecutor(mock_panel)
        action = MagicMock()
        action.type = MagicMock()
        action.type.value = "nonexistent_action"
        action.params = {}
        with pytest.raises(ValueError):
            await executor.execute(action)
