"""Effect implementations for the iPixel Color panel.

Effects are compound actions that combine multiple panel commands
to create animations like rainbows, flashes, fireworks, etc.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import random
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .controller import PanelController

logger = logging.getLogger(__name__)

# A curated palette of vivid colors for effects (hex strings)
RAINBOW_COLORS = [
    "FF0000",  # red
    "FF7F00",  # orange
    "FFFF00",  # yellow
    "00FF00",  # green
    "0000FF",  # blue
    "4B0082",  # indigo
    "9400D3",  # violet
]

PARTY_COLORS = [
    "FF0000",
    "00FF00",
    "0000FF",
    "FFFF00",
    "FF00FF",
    "00FFFF",
    "FFFFFF",
]

HEART_COLORS = ["FF0000", "FF1493", "FF69B4", "DC143C"]


class EffectRunner:
    """Runs compound visual effects on the panel.

    Each effect is an async method that takes a PanelController
    and optional parameters. Effects are designed to be cancellable.
    """

    def __init__(self, panel: PanelController) -> None:
        self.panel = panel
        self._current_task: asyncio.Task[None] | None = None

    @property
    def running(self) -> bool:
        """Whether an effect is currently running."""
        return self._current_task is not None and not self._current_task.done()

    def cancel(self) -> None:
        """Cancel the currently running effect."""
        if self._current_task and not self._current_task.done():
            self._current_task.cancel()
            self._current_task = None

    async def run(
        self,
        effect_name: str,
        duration_seconds: float | None = None,
        **params: object,
    ) -> None:
        """Run a named effect, cancelling any currently running one."""
        self.cancel()
        method = getattr(self, f"effect_{effect_name}", None)
        if method is None:
            raise ValueError(f"Unknown effect: {effect_name}")
        self._current_task = asyncio.create_task(
            self._run_with_duration(method, duration_seconds, **params)
        )
        await self._current_task

    async def _run_with_duration(
        self,
        method: object,
        duration_seconds: float | None,
        **params: object,
    ) -> None:
        """Run an effect method, optionally stopping after a duration."""
        try:
            if duration_seconds is not None:
                await asyncio.wait_for(
                    method(**params),  # type: ignore[operator]
                    timeout=duration_seconds,
                )
            else:
                await method(**params)  # type: ignore[operator]
        except TimeoutError:
            logger.debug("Effect finished (duration reached)")
        except asyncio.CancelledError:
            logger.debug("Effect cancelled")
            raise

    # --- Effect implementations ---

    async def effect_rainbow(
        self,
        cycles: int = 3,
        delay: float = 0.3,
        **_: object,
    ) -> None:
        """Cycle through rainbow colors as full-panel text backgrounds."""
        info = self.panel.device_info
        " " * (info.width // 4 if info else 8)  # blank-ish text
        for i in range(cycles * len(RAINBOW_COLORS)):
            color = RAINBOW_COLORS[i % len(RAINBOW_COLORS)]
            try:
                await self.panel.send_text(
                    "RAINBOW",
                    animation="static",
                    color=color,
                    bg_color="000000",
                )
            except Exception:
                logger.warning("Rainbow frame failed", exc_info=True)
                break
            await asyncio.sleep(delay)

    async def effect_flash(
        self,
        count: int = 5,
        color: str = "FFFFFF",
        delay: float = 0.15,
        **_: object,
    ) -> None:
        """Flash the panel on and off."""
        for _ in range(count):
            try:
                # Use a space instead of empty string — pypixelcolor
                # requires text length >= 1
                await self.panel.send_text(
                    " ", animation="static", color=color, bg_color=color
                )
                await asyncio.sleep(delay)
                await self.panel.clear()
                await asyncio.sleep(delay)
            except Exception:
                logger.warning("Flash frame failed", exc_info=True)
                break

    async def effect_firework(
        self,
        bursts: int = 3,
        **_: object,
    ) -> None:
        """Simulate fireworks with random pixel bursts."""
        info = self.panel.device_info
        width = info.width if info else 32
        height = info.height if info else 32

        for _ in range(bursts):
            cx = random.randint(2, max(3, width - 3))
            cy = random.randint(2, max(3, height - 3))
            color = random.choice(PARTY_COLORS)
            # Draw a small burst pattern
            for dx, dy in [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1)]:
                x, y = cx + dx, cy + dy
                if 0 <= x < width and 0 <= y < height:
                    with contextlib.suppress(Exception):
                        await self.panel.set_pixel(x, y, color)
            await asyncio.sleep(0.1)
            # Fade out
            for dx, dy in [(0, 0), (1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1)]:
                x, y = cx + dx, cy + dy
                if 0 <= x < width and 0 <= y < height:
                    with contextlib.suppress(Exception):
                        await self.panel.set_pixel(x, y, "000000")
            await asyncio.sleep(0.15)

    async def effect_heart(
        self,
        count: int = 3,
        delay: float = 0.4,
        **_: object,
    ) -> None:
        """Display a pulsing heart."""
        color = random.choice(HEART_COLORS)
        for i in range(count):
            try:
                await self.panel.send_text(
                    "<3",
                    animation="static",
                    color=color if i % 2 == 0 else "550000",
                )
            except Exception:
                logger.warning("Heart frame failed", exc_info=True)
                break
            await asyncio.sleep(delay)

    async def effect_scroll_text(
        self,
        text: str = "Hello!",
        color: str = "00FF00",
        speed: int = 80,
        repeats: int = 1,
        **_: object,
    ) -> None:
        """Scroll custom text across the panel."""
        for _ in range(repeats):
            try:
                await self.panel.send_text(
                    text,
                    animation="scroll_left",
                    speed=speed,
                    color=color,
                )
            except Exception:
                logger.warning("Scroll text failed", exc_info=True)
                break
            # Wait for scroll to finish (approximate)
            await asyncio.sleep(max(2.0, len(text) * 0.3))

    async def effect_party(
        self,
        duration: float = 5.0,
        **_: object,
    ) -> None:
        """Party mode: rapid color cycling with random text."""
        messages = ["PARTY!", "WOO!", "LET'S GO!", "TGIF!", "HYPE!"]
        start = asyncio.get_event_loop().time()
        i = 0
        while asyncio.get_event_loop().time() - start < duration:
            color = PARTY_COLORS[i % len(PARTY_COLORS)]
            msg = messages[i % len(messages)]
            try:
                await self.panel.send_text(
                    msg,
                    animation="blink",
                    color=color,
                    speed=100,
                )
            except Exception:
                logger.warning("Party frame failed", exc_info=True)
                break
            i += 1
            await asyncio.sleep(0.5)
