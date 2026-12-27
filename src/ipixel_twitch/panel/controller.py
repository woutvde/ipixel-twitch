"""Panel controller wrapping pypixelcolor for iPixel Color LED matrix control."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from pypixelcolor import AsyncClient, scan_devices
from pypixelcolor.models import DeviceInfo, TextAnimation

from ..config.models import PanelConfig

logger = logging.getLogger(__name__)

# Map our string animation names to pypixelcolor's TextAnimation enum.
# Built dynamically with getattr fallbacks because newer animations
# (e.g. LASER) may not exist in older pypixelcolor releases on PyPI.
def _build_animation_map() -> dict[str, TextAnimation]:
    candidates = [
        "STATIC",
        "SCROLL_LEFT",
        "SCROLL_RIGHT",
        "SCROLL_UP",
        "SCROLL_DOWN",
        "BLINK",
        "FADE",
        "SNOWFLAKE",
        "LASER",
    ]
    result: dict[str, TextAnimation] = {}
    for name in candidates:
        member = getattr(TextAnimation, name, None)
        if member is not None:
            result[name.lower()] = member
    return result


_ANIMATION_MAP: dict[str, TextAnimation] = _build_animation_map()


class PanelController:
    """High-level controller for an iPixel Color LED panel.

    Wraps pypixelcolor's AsyncClient with connection management,
    auto-reconnect, and a clean action-based API.
    """

    def __init__(
        self,
        config: PanelConfig,
        on_status_change: Callable[[str], None] | None = None,
    ) -> None:
        self.config = config
        self._client: AsyncClient | None = None
        self._device_info: DeviceInfo | None = None
        self._connected = False
        self._connect_lock = asyncio.Lock()
        self._on_status_change = on_status_change or (lambda _: None)
        self._reconnect_task: asyncio.Task[None] | None = None
        self._running = False

    @property
    def connected(self) -> bool:
        """Whether the panel is currently connected."""
        return self._connected

    @property
    def device_info(self) -> DeviceInfo | None:
        """Cached device info, available after connect."""
        return self._device_info

    def _set_status(self, status: str) -> None:
        logger.info("Panel status: %s", status)
        self._on_status_change(status)

    async def scan(self, scan_timeout: float = 5.0) -> list[dict[str, Any]]:
        """Scan for nearby iPixel Color devices."""
        self._set_status("scanning")
        try:
            devices = await scan_devices(timeout=scan_timeout)
            result = [
                {"address": d.address, "name": d.name or "Unknown", "rssi": getattr(d, "rssi", 0)}
                for d in devices
            ]
            self._set_status(f"found {len(result)} device(s)")
            return result
        except Exception as e:
            self._set_status(f"scan error: {e}")
            logger.exception("Device scan failed")
            return []

    async def scan_raw(self, scan_timeout: float = 5.0) -> list[dict[str, Any]]:
        """Scan for ALL nearby BLE devices (no name filter).

        Useful for diagnostics: if the panel appears here but not in
        scan(), its BLE name doesn't contain 'LED'.
        """
        self._set_status("scanning (raw, all devices)")
        try:
            from bleak import BleakScanner

            devices = await BleakScanner.discover(timeout=scan_timeout)
            result = [
                {
                    "address": d.address,
                    "name": d.name or "(no name)",
                    "rssi": getattr(d, "rssi", 0),
                }
                for d in devices
            ]
            self._set_status(f"found {len(result)} total BLE device(s)")
            return result
        except Exception as e:
            self._set_status(f"raw scan error: {e}")
            logger.exception("Raw device scan failed")
            return []

    async def connect(self) -> bool:
        """Connect to the panel. Auto-scans if no address is configured.

        Includes retry logic with exponential backoff for flaky BLE
        connections — iPixel panels occasionally time out on first
        attempt, especially after a previous disconnect.
        """
        async with self._connect_lock:
            if self._connected:
                return True

            address = self.config.device_address

            if not address:
                self._set_status("scanning for panel...")
                try:
                    devices = await scan_devices(timeout=8.0)
                except Exception as e:
                    self._set_status(f"scan error: {e}")
                    logger.warning("Panel scan failed: %s", e)
                    return False
                if not devices:
                    self._set_status("no panel found")
                    return False
                # Filter by name if configured
                if self.config.device_name:
                    name_lower = self.config.device_name.lower()
                    devices = [
                        d for d in devices if d.name and name_lower in d.name.lower()
                    ]
                    if not devices:
                        self._set_status(
                            f"no panel matching '{self.config.device_name}'"
                        )
                        return False
                address = devices[0].address
                logger.info("Auto-selected device: %s (%s)", address, devices[0].name)

            max_retries = 3
            for attempt in range(1, max_retries + 1):
                self._set_status(
                    f"connecting to {address} (attempt {attempt}/{max_retries})..."
                )
                try:
                    return await self._do_connect(address)
                except Exception as e:
                    logger.warning(
                        "Connection attempt %d/%d failed: %s", attempt, max_retries, e
                    )
                    await self._clear_client()
                    if attempt < max_retries:
                        wait = attempt * 2  # 2s, 4s, 6s...
                        self._set_status(f"retrying in {wait}s...")
                        await asyncio.sleep(wait)

            self._set_status(f"connection failed after {max_retries} attempts")
            return False

    async def _do_connect(self, address: str) -> bool:
        """Single connection attempt to the panel."""
        # write_with_response was added after PyPI 0.5.0 —
        # only pass it if the installed version supports it
        import inspect

        sig = inspect.signature(AsyncClient.__init__)
        kwargs: dict[str, Any] = {}
        if "write_with_response" in sig.parameters:
            kwargs["write_with_response"] = self.config.write_with_response

        client = AsyncClient(address, **kwargs)
        self._client = client
        try:
            info = await client.connect()
        except BaseException:
            await self._clear_client()
            raise
        self._device_info = info
        self._connected = True
        self._running = True
        self._set_status(
            f"connected: {info.width}x{info.height} panel"
            if info
            else "connected"
        )
        # Apply default brightness on connect
        try:
            await client.set_brightness(self.config.default_brightness)
        except Exception:
            logger.warning("Failed to set default brightness", exc_info=True)
        return True

    async def _clear_client(self) -> None:
        client = self._client
        self._client = None
        self._connected = False
        self._device_info = None
        if client:
            try:
                await client.disconnect()
            except Exception:
                logger.warning("Error during disconnect", exc_info=True)

    async def disconnect(self) -> None:
        """Disconnect from the panel."""
        self._running = False
        if self._reconnect_task:
            self._reconnect_task.cancel()
            self._reconnect_task = None
        await self._clear_client()
        self._set_status("disconnected")

    async def _ensure_connected(self) -> bool:
        """Ensure we have an active connection, reconnecting if needed."""
        if self._connected and self._client:
            return True
        return await self.connect()

    async def _execute(self, method_name: str, *args: Any, **kwargs: Any) -> Any:
        """Execute a pypixelcolor client method with auto-reconnect."""
        if not await self._ensure_connected():
            raise ConnectionError("Panel not connected")
        assert self._client is not None
        method = getattr(self._client, method_name)
        try:
            return await method(*args, **kwargs)
        except (ValueError, TypeError):
            # Validation/parameter errors — don't mark as disconnected,
            # the connection is still fine
            logger.warning("Command %s validation error", method_name, exc_info=True)
            raise
        except Exception:
            # Connection-level errors — mark as disconnected for auto-reconnect
            logger.warning(
                "Command %s failed, marking disconnected", method_name, exc_info=True
            )
            await self._clear_client()
            raise

    # --- High-level action methods ---

    async def send_text(
        self,
        text: str,
        *,
        animation: str = "scroll_left",
        speed: int = 80,
        color: str = "ffffff",
        bg_color: str | None = None,
        rainbow_mode: int = 0,
        save_slot: int = 0,
    ) -> None:
        """Display text on the panel."""
        default_anim = getattr(TextAnimation, "SCROLL_LEFT", None) or getattr(
            TextAnimation, "STATIC", None
        )
        anim = _ANIMATION_MAP.get(animation.lower(), default_anim)
        await self._execute(
            "send_text",
            text,
            animation=anim,
            speed=speed,
            color=color,
            bg_color=bg_color,
            rainbow_mode=rainbow_mode,
            save_slot=save_slot,
        )

    async def send_username(
        self,
        username: str,
        *,
        color: str = "00ff00",
        animation: str = "scroll_left",
        speed: int = 80,
    ) -> None:
        """Display a Twitch username on the panel with a fun prefix."""
        text = f"*** {username} ***"
        await self.send_text(
            text,
            animation=animation,
            speed=speed,
            color=color,
        )

    async def send_image(
        self, path: str, *, resize_method: str = "crop", save_slot: int = 0
    ) -> None:
        """Display an image or GIF on the panel."""
        await self._execute(
            "send_image", path, resize_method=resize_method, save_slot=save_slot
        )

    async def set_brightness(self, level: int) -> None:
        """Set panel brightness (0-100)."""
        await self._execute("set_brightness", max(0, min(100, int(level))))

    async def set_power(self, on: bool) -> None:
        """Turn the panel on or off."""
        await self._execute("set_power", on)

    async def set_fun_mode(self, enable: bool) -> None:
        """Enable or disable fun mode."""
        await self._execute("set_fun_mode", enable)

    async def set_rhythm_mode(self, style: int = 0, **levels: int) -> None:
        """Set rhythm mode with optional per-band levels."""
        await self._execute("set_rhythm_mode", style=style, **levels)

    async def set_clock_mode(
        self,
        style: int = 1,
        show_date: bool = True,
        format_24: bool = True,
    ) -> None:
        """Set clock mode."""
        await self._execute(
            "set_clock_mode",
            style=style,
            show_date=show_date,
            format_24=format_24,
        )

    async def set_pixel(self, x: int, y: int, color: str) -> None:
        """Set a single pixel color (hex string, e.g. 'FF0000')."""
        await self._execute("set_pixel", x, y, color)

    async def clear(self) -> None:
        """Clear the panel."""
        await self._execute("clear")

    async def show_slot(self, number: int) -> None:
        """Show a saved slot."""
        await self._execute("show_slot", number)

    async def get_device_info(self) -> DeviceInfo | None:
        """Get device info from the panel (returns cached info after connect)."""
        if not await self._ensure_connected():
            return None
        assert self._client is not None
        return self._client.get_device_info()
