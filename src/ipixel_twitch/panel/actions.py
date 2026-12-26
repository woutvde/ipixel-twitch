"""Action executor: translates ActionConfig entries into panel commands."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

from ..config.models import ActionConfig, ActionType
from .effects import EffectRunner

if TYPE_CHECKING:
    from .controller import PanelController

logger = logging.getLogger(__name__)

# Actions handled by the EffectRunner rather than direct panel commands
_EFFECT_ACTIONS = {
    ActionType.EFFECT_RAINBOW: "rainbow",
    ActionType.EFFECT_FLASH: "flash",
    ActionType.EFFECT_FIREWORK: "firework",
    ActionType.EFFECT_HEART: "heart",
    ActionType.EFFECT_SCROLL_TEXT: "scroll_text",
}


class ActionExecutor:
    """Executes ActionConfig entries against a PanelController."""

    def __init__(self, panel: PanelController) -> None:
        self.panel = panel
        self.effects = EffectRunner(panel)

    async def execute(
        self,
        action: ActionConfig,
        *,
        username: str = "",
        message: str = "",
    ) -> None:
        """Execute a single action config.

        Args:
            action: The action configuration to execute.
            username: Twitch username of the redeemer (for templating).
            message: Optional user message from the redemption.
        """
        action_type = action.type
        params = {**action.params}

        # Template substitution in params
        params = self._substitute(params, username=username, message=message)

        logger.info(
            "Executing action %s (user=%s, params=%s)",
            action_type.value,
            username,
            params,
        )

        if action_type in _EFFECT_ACTIONS:
            effect_name = _EFFECT_ACTIONS[action_type]
            await self.effects.run(
                effect_name,
                duration_seconds=action.duration_seconds,
                **params,
            )
            return

        handler = getattr(self, f"_do_{action_type.value}", None)
        if handler is None:
            logger.error("No handler for action type: %s", action_type)
            raise ValueError(f"Unsupported action type: {action_type}")
        # Extract username/message from params (they take precedence over
        # the execute() kwargs) to avoid duplicate keyword argument errors.
        param_username = params.pop("username", username)
        param_message = params.pop("message", message)
        await handler(username=param_username, message=param_message, **params)

    def _substitute(
        self, params: dict[str, Any], *, username: str, message: str
    ) -> dict[str, Any]:
        """Substitute {username} and {message} templates in param values."""
        result = {}
        for key, value in params.items():
            if isinstance(value, str):
                value = value.replace("{username}", username).replace(
                    "{message}", message
                )
            result[key] = value
        return result

    # --- Direct action handlers ---

    async def _do_send_text(self, username: str = "", message: str = "", **params: Any) -> None:
        text = params.pop("text", "Hello!")
        await self.panel.send_text(text, **params)

    async def _do_send_username(self, username: str = "", message: str = "", **params: Any) -> None:
        if not username:
            logger.warning("send_username called without username")
            return
        await self.panel.send_username(username, **params)

    async def _do_send_message(self, username: str = "", message: str = "", **params: Any) -> None:
        if not message:
            logger.warning("send_message called without message")
            return
        text = f"{username}: {message}" if username else message
        await self.panel.send_text(text, **params)

    async def _do_set_brightness(self, username: str = "", message: str = "", **params: Any) -> None:
        level = params.pop("level", params.pop("brightness", 80))
        await self.panel.set_brightness(int(level))

    async def _do_set_power(self, username: str = "", message: str = "", **params: Any) -> None:
        on = params.pop("on", True)
        if isinstance(on, str):
            on = on.lower() in ("true", "1", "yes", "on")
        await self.panel.set_power(bool(on))

    async def _do_set_fun_mode(self, username: str = "", message: str = "", **params: Any) -> None:
        enable = params.pop("enable", True)
        if isinstance(enable, str):
            enable = enable.lower() in ("true", "1", "yes", "on")
        await self.panel.set_fun_mode(bool(enable))

    async def _do_set_rhythm_mode(self, username: str = "", message: str = "", **params: Any) -> None:
        style = int(params.pop("style", 0))
        await self.panel.set_rhythm_mode(style=style, **params)

    async def _do_set_clock_mode(self, username: str = "", message: str = "", **params: Any) -> None:
        await self.panel.set_clock_mode(**params)

    async def _do_set_pixel(self, username: str = "", message: str = "", **params: Any) -> None:
        x = int(params.pop("x", 0))
        y = int(params.pop("y", 0))
        color = params.pop("color", "FFFFFF")
        await self.panel.set_pixel(x, y, color)

    async def _do_clear(self, username: str = "", message: str = "", **params: Any) -> None:
        await self.panel.clear()

    async def _do_show_slot(self, username: str = "", message: str = "", **params: Any) -> None:
        number = int(params.pop("number", params.pop("slot", 1)))
        await self.panel.show_slot(number)

    async def _do_send_image(self, username: str = "", message: str = "", **params: Any) -> None:
        path = params.pop("path", "")
        if not path:
            logger.warning("send_image called without path")
            return
        await self.panel.send_image(path, **params)


def build_action_executor(panel: PanelController) -> ActionExecutor:
    """Factory for ActionExecutor."""
    return ActionExecutor(panel)
