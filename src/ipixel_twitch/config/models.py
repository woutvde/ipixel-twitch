"""Pydantic models for application configuration."""

from __future__ import annotations

import enum
from typing import Any

from pydantic import BaseModel, Field


class ActionType(enum.StrEnum):
    """Types of actions that can be triggered on the panel."""

    SEND_TEXT = "send_text"
    SEND_USERNAME = "send_username"
    SEND_MESSAGE = "send_message"
    SET_BRIGHTNESS = "set_brightness"
    SET_POWER = "set_power"
    SET_FUN_MODE = "set_fun_mode"
    SET_RHYTHM_MODE = "set_rhythm_mode"
    SET_CLOCK_MODE = "set_clock_mode"
    SET_PIXEL = "set_pixel"
    CLEAR = "clear"
    SHOW_SLOT = "show_slot"
    SEND_IMAGE = "send_image"
    EFFECT_RAINBOW = "effect_rainbow"
    EFFECT_FLASH = "effect_flash"
    EFFECT_FIREWORK = "effect_firework"
    EFFECT_HEART = "effect_heart"
    EFFECT_SCROLL_TEXT = "effect_scroll_text"


class TextAnimation(enum.StrEnum):
    """Text animation styles matching pypixelcolor's TextAnimation."""

    STATIC = "static"
    SCROLL_LEFT = "scroll_left"
    SCROLL_RIGHT = "scroll_right"
    SCROLL_UP = "scroll_up"
    SCROLL_DOWN = "scroll_down"
    BLINK = "blink"
    FADE = "fade"
    SNOWFLAKE = "snowflake"
    LASER = "laser"


class ActionConfig(BaseModel):
    """Configuration for a single panel action."""

    type: ActionType
    params: dict[str, Any] = Field(default_factory=dict)
    duration_seconds: float | None = Field(
        default=None,
        ge=0,
        allow_inf_nan=False,
        description="How long the effect runs before reverting (None = persistent)",
    )


class RewardMapping(BaseModel):
    """Maps a Twitch channel point reward to one or more panel actions."""

    reward_id: str = Field(description="Twitch reward ID (UUID)")
    reward_name: str = Field(default="", description="Human-readable reward name")
    enabled: bool = True
    actions: list[ActionConfig] = Field(default_factory=list)
    cooldown_seconds: float = Field(
        default=0.0,
        ge=0,
        allow_inf_nan=False,
        description="Per-user cooldown between redemptions triggering actions",
    )
    require_message: bool = Field(
        default=False,
        description="If True, only trigger when the redemption includes a user message",
    )


class PanelConfig(BaseModel):
    """Configuration for the iPixel Color panel connection."""

    device_address: str = Field(
        default="",
        description="BLE device address (e.g. '1D:6B:5E:B5:A5:54') or empty to auto-scan",
    )
    device_name: str = Field(
        default="",
        description="BLE device name filter for auto-scan (e.g. 'iPixel')",
    )
    auto_connect: bool = True
    reconnect_interval_seconds: float = Field(
        default=5.0, ge=0, allow_inf_nan=False
    )
    default_brightness: int = Field(default=80, ge=0, le=100)
    write_with_response: bool = True


class TwitchConfig(BaseModel):
    """Configuration for the Twitch integration."""

    channel_name: str = Field(default="", description="Twitch channel to listen on")
    bot_token: str = Field(default="", description="OAuth token for the bot account")
    bot_nick: str = Field(default="", description="Bot account username")
    client_id: str = Field(default="", description="Twitch application client ID")
    client_secret: str = Field(default="", description="Twitch application client secret")
    redirect_uri: str = Field(default="http://localhost:8765/callback")
    eventsub_transport: str = Field(
        default="websocket",
        description="EventSub transport: 'websocket' or 'webhook'",
    )
    webhook_port: int = Field(default=8765, ge=1, le=65535)


class AppConfig(BaseModel):
    """Root application configuration."""

    twitch: TwitchConfig = Field(default_factory=TwitchConfig)
    panel: PanelConfig = Field(default_factory=PanelConfig)
    rewards: list[RewardMapping] = Field(default_factory=list)
    global_cooldown_seconds: float = Field(
        default=2.0,
        ge=0,
        allow_inf_nan=False,
        description="Minimum seconds between any two panel actions (rate limit)",
    )
    queue_max_size: int = Field(
        default=50, gt=0, description="Max pending actions in queue"
    )
    log_level: str = "INFO"
    start_minimized: bool = False
    start_with_windows: bool = False

    def find_reward(self, reward_id: str) -> RewardMapping | None:
        """Find a reward mapping by Twitch reward ID."""
        for r in self.rewards:
            if r.reward_id == reward_id:
                return r
        return None
