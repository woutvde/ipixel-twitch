"""GUI application orchestrator: runs the event loop + tkinter in harmony."""

from __future__ import annotations

import asyncio
import logging
import sys
import threading
from typing import Any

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
        self._quitting = False

    def _run_async_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Run the asyncio event loop in a background thread."""
        com_initialized = False
        if sys.platform == "win32":
            try:
                import ctypes

                result = ctypes.windll.ole32.CoInitializeEx(None, 0x0)
                if result not in (0, 1):
                    raise OSError(
                        f"CoInitializeEx failed: 0x{result & 0xFFFFFFFF:08X}"
                    )
                com_initialized = True
            except Exception:
                logger.debug("COM MTA init failed", exc_info=True)

        asyncio.set_event_loop(loop)
        self._loop = loop
        self.engine._loop = loop  # type: ignore[attr-defined]
        try:
            loop.run_forever()
        finally:
            if com_initialized:
                import ctypes

                ctypes.windll.ole32.CoUninitialize()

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
        if threading.current_thread() is threading.main_thread():
            self._quit()
        elif self._window:
            self._window.after(0, self._quit)

    def _quit(self) -> None:
        if self._quitting:
            return
        self._quitting = True
        logger.info("Quitting application")

        async def _shutdown() -> None:
            try:
                await self.engine.stop()  # type: ignore[attr-defined]
            finally:
                await self.engine.config_store.close()  # type: ignore[attr-defined]

        if self._loop and self._loop.is_running():
            future = asyncio.run_coroutine_threadsafe(_shutdown(), self._loop)
            try:
                future.result(timeout=5.0)
            except Exception:
                logger.warning("Error during application shutdown", exc_info=True)

        if self._tray:
            self._tray.stop()

        loop = self._loop
        if loop:
            loop.call_soon_threadsafe(loop.stop)
            if self._loop_thread:
                self._loop_thread.join(timeout=5.0)
            if not self._loop_thread or not self._loop_thread.is_alive():
                loop.close()
            self._loop = None

        if self._window:
            try:
                self._window.destroy()
            except Exception:
                logger.debug("Window was already destroyed", exc_info=True)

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

        # Load config first
        async def _initialize() -> Any:
            await self.engine.config_store.connect()  # type: ignore[attr-defined]
            try:
                return await self.engine.load_config()  # type: ignore[attr-defined]
            except BaseException:
                await self.engine.config_store.close()  # type: ignore[attr-defined]
                raise

        config = None
        future = asyncio.run_coroutine_threadsafe(_initialize(), loop)
        try:
            config = future.result(timeout=5.0)
            self.start_minimized = config.start_minimized
        except Exception:
            logger.warning("Failed to load config on startup", exc_info=True)
            loop.call_soon_threadsafe(loop.stop)
            if self._loop_thread:
                self._loop_thread.join(timeout=5.0)
            if not self._loop_thread or not self._loop_thread.is_alive():
                loop.close()
            raise

        # Create tray icon
        self._tray = TrayIcon(
            on_show=self._on_show_window,
            on_quit=self._on_quit,
            on_toggle=self._on_toggle_engine,
        )
        self._tray.start()

        # Create main window
        original_on_status = self.engine._on_status
        self._window = DashboardWindow(
            self.engine,
            on_close=self._on_hide_window,
        )

        # Connect engine status callback to tray updates
        window_on_status = self.engine._on_status

        def combined_on_status(status: object) -> None:
            original_on_status(status)
            if window_on_status != original_on_status:
                window_on_status(status)
            self._on_engine_status(status)

        self.engine._on_status = combined_on_status  # type: ignore[attr-defined]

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
