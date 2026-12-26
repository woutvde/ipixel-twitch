"""Windows system tray icon for ipixel-twitch."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

import pystray
from PIL import Image, ImageDraw

logger = logging.getLogger(__name__)


def _create_icon_image(color: str = "#9146FF") -> Image.Image:
    """Create a simple LED-matrix-style icon."""
    size = 64
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    # Draw a 4x4 grid of dots representing an LED matrix
    dot_size = 10
    gap = 4
    offset = (size - (4 * dot_size + 3 * gap)) // 2
    for row in range(4):
        for col in range(4):
            x = offset + col * (dot_size + gap)
            y = offset + row * (dot_size + gap)
            # Rainbow-ish pattern
            hue = (row * 4 + col) / 16.0
            r = int(255 * max(0, 1 - abs(hue * 6 - 0)))
            g = int(255 * max(0, 1 - abs(hue * 6 - 2)))
            b = int(255 * max(0, 1 - abs(hue * 6 - 4)))
            draw.ellipse(
                [x, y, x + dot_size, y + dot_size],
                fill=(min(r + 80, 255), min(g + 80, 255), min(b + 80, 255), 255),
            )
    return image


def _create_status_icon(status: str) -> Image.Image:
    """Create an icon reflecting current status."""
    if "connected" in status.lower() and "dis" not in status.lower():
        return _create_icon_image("#00CC66")
    elif "error" in status.lower() or "fail" in status.lower():
        return _create_icon_image("#FF4444")
    return _create_icon_image("#9146FF")


class TrayIcon:
    """System tray icon with context menu."""

    def __init__(
        self,
        on_show: Callable[[], None],
        on_quit: Callable[[], None],
        on_toggle: Callable[[], None] | None = None,
    ) -> None:
        self.on_show = on_show
        self.on_quit = on_quit
        self.on_toggle = on_toggle
        self._icon: pystray.Icon | None = None
        self._thread: threading.Thread | None = None
        self._running = False
        self._status = "disconnected"
        self._running_state = False

    def _build_menu(self) -> pystray.Menu:
        # pystray calling conventions:
        #   text callables:  called as text(item)          -> 1 arg
        #   action callbacks: called as action(icon, item)  -> 2 args
        return pystray.Menu(
            pystray.MenuItem(
                "Show Dashboard",
                lambda icon, item: self.on_show(),
                default=True,
            ),
            pystray.MenuItem(
                lambda item: "Stop" if self._running_state else "Start",
                lambda icon, item: self.on_toggle() if self.on_toggle else None,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                lambda item: f"Panel: {self._status}",
                None,
                enabled=False,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit", lambda icon, item: self.on_quit()),
        )

    def run(self) -> None:
        """Run the tray icon (blocking). Call from a thread."""
        try:
            self._icon = pystray.Icon(
                "ipixel-twitch",
                icon=_create_status_icon(self._status),
                title="iPixel Twitch",
                menu=self._build_menu(),
            )
            self._running = True
            self._icon.run()
        except Exception:
            logger.exception("Tray icon failed to start")

    def start(self) -> None:
        """Start the tray icon in a background thread."""
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self.run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """Stop the tray icon."""
        self._running = False
        if self._icon:
            self._icon.stop()

    def update_status(self, panel_status: str, running: bool) -> None:
        """Update the tray icon to reflect current status."""
        self._status = panel_status
        self._running_state = running
        if self._icon:
            self._icon.icon = _create_status_icon(panel_status)
            self._icon.menu = self._build_menu()
            self._icon.update_menu()
