"""GUI application orchestrator: runs the event loop + tkinter in harmony."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
import threading

logger = logging.getLogger(__name__)


class GuiApp:
    """Orchestrates the asyncio engine loop and the tkinter GUI loop.

    tkinter requires its own main thread. asyncio runs in a background
    thread with its own event loop. Communication happens via
    thread-safe callbacks and queue polling.
    """

    def __init__(self, engine: object, *, start_minimized: bool = False) -> None:
        self.engine = engine  # Engine
        self.start_minimized = start_minimized
        self._loop: asyncio.AbstractEventLoop | None = None
        self._loop_thread: threading.Thread | None = None
        self._tray = None
        self._window = None

    def _run_async_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Run the asyncio event loop in a background thread."""
        # Initialize COM as MTA (Multi-Threaded Apartment) on Windows.
        # bleak's WinRT backend requires MTA — without this, BLE operations
        # fail with 'Thread is configured for Windows GUI but callbacks are
        # not working' because fresh threads default to STA on first COM call.
        if sys.platform == "win32":
            try:
                import ctypes

                coinit_multithreaded = 0x0
                ctypes.oledll.OleInitialize()
                ctypes.windll.ole32.CoInitializeEx(
                    None, coinit_multithreaded
                )
            except Exception:
                logger.debug("COM MTA init failed (may already be initialized)")

        asyncio.set_event_loop(loop)
        self._loop = loop
        # Store loop reference on engine for cross-thread calls
        self.engine._loop = loop  # type: ignore[attr-defined]
        loop.run_forever()

    def _start_async_loop(self) -> asyncio.AbstractEventLoop:
        """Start the asyncio loop in a background thread."""
        loop = asyncio.new_event_loop()
        self._loop_thread = threading.Thread(
            target=self._run_async_loop,
            args=(loop,),
            daemon=True,
        )
        self._loop_thread.start()
        # Wait for loop to be assigned
        import time

        for _ in range(100):
            if self._loop is not None:
                break
            time.sleep(0.01)
        return loop

    def _on_show_window(self) -> None:
        """Show the dashboard window (called from tray)."""
        if self._window:
            self._window.after(0, self._window.deiconify)

    def _on_hide_window(self) -> None:
        """Hide the dashboard window to tray."""
        if self._window:
            self._window.withdraw()

    def _on_quit(self) -> None:
        """Quit the application."""
        logger.info("Quitting application")

        # Stop engine
        if self._loop and self.engine:
            future = asyncio.run_coroutine_threadsafe(
                self.engine.stop(), self._loop
            )
            with contextlib.suppress(Exception):
                future.result(timeout=5.0)

        # Stop tray
        if self._tray:
            self._tray.stop()

        # Stop async loop
        if self._loop:
            self._loop.call_soon_threadsafe(self._loop.stop)

        # Destroy window
        if self._window:
            self._window.after(0, self._window.destroy)

        sys.exit(0)

    def _on_toggle_engine(self) -> None:
        """Toggle engine start/stop from tray."""
        if not self._loop or not self.engine:
            return
        if self.engine.status.running:
            asyncio.run_coroutine_threadsafe(self.engine.stop(), self._loop)
        else:
            asyncio.run_coroutine_threadsafe(self.engine.start(), self._loop)

    def _on_engine_status(self, status: object) -> None:
        """Update tray icon from engine status."""
        if self._tray:
            self._tray.update_status(
                status.panel_status,  # type: ignore[attr-defined]
                status.running,  # type: ignore[attr-defined]
            )

    def run(self) -> None:
        """Run the GUI application (blocking, must be called from main thread)."""
        from ipixel_twitch.gui.tray import TrayIcon
        from ipixel_twitch.gui.windows.main_window import DashboardWindow

        # Start asyncio loop in background
        loop = self._start_async_loop()

        # Connect engine status callback to tray updates
        original_on_status = self.engine._on_status

        def combined_on_status(status: object) -> None:
            original_on_status(status)
            self._on_engine_status(status)

        self.engine._on_status = combined_on_status  # type: ignore[attr-defined]

        # Load config first
        config = None
        future = asyncio.run_coroutine_threadsafe(
            self.engine.load_config(), loop
        )
        try:
            config = future.result(timeout=5.0)
            self.start_minimized = config.start_minimized
        except Exception:
            logger.warning("Failed to load config on startup", exc_info=True)

        # Create tray icon
        self._tray = TrayIcon(
            on_show=self._on_show_window,
            on_quit=self._on_quit,
            on_toggle=self._on_toggle_engine,
        )
        self._tray.start()

        # Create main window
        self._window = DashboardWindow(
            self.engine,
            on_close=self._on_hide_window,
        )

        # Optionally auto-start the engine
        if config and config.twitch.channel_name and config.panel.auto_connect:
            self._window.after(
                1000,
                lambda: asyncio.run_coroutine_threadsafe(
                    self.engine.start(), loop
                ),
            )

        # Start minimized?
        if self.start_minimized:
            self._window.withdraw()

        # Run tkinter main loop (blocking)
        try:
            self._window.mainloop()
        except KeyboardInterrupt:
            pass
        finally:
            self._on_quit()
