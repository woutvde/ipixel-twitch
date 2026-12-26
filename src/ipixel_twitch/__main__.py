"""Command-line interface and main entry point for ipixel-twitch."""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

from ipixel_twitch import __version__

logger = logging.getLogger(__name__)


def build_parser() -> argparse.ArgumentParser:
    """Build the argument parser."""
    parser = argparse.ArgumentParser(
        prog="ipixel-twitch",
        description="Twitch channel points middleware for iPixel Color LED panels",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run without GUI (console mode)",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging level (default: INFO)",
    )
    parser.add_argument(
        "--config-db",
        default=None,
        help="Path to configuration database (default: platform-specific)",
    )
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # scan command
    scan_parser = subparsers.add_parser("scan", help="Scan for iPixel devices")
    scan_parser.add_argument(
        "--timeout", type=float, default=5.0, help="Scan timeout in seconds"
    )
    scan_parser.add_argument(
        "--raw",
        action="store_true",
        help="Show ALL BLE devices (no name filter) for diagnostics",
    )

    # test command
    test_parser = subparsers.add_parser("test", help="Test a panel action")
    test_parser.add_argument("action", help="Action type (e.g. send_text, effect_rainbow)")
    test_parser.add_argument(
        "--param",
        action="append",
        default=[],
        help="Action parameter as key=value (can be repeated)",
    )

    # rewards command
    subparsers.add_parser(
        "rewards", help="List Twitch channel point rewards"
    )

    return parser


async def _cmd_scan(scan_timeout: float, raw: bool = False) -> int:
    """Scan for iPixel devices."""
    from ipixel_twitch.config.models import PanelConfig
    from ipixel_twitch.panel.controller import PanelController

    panel = PanelController(PanelConfig())
    if raw:
        print(f"Scanning for ALL BLE devices ({scan_timeout}s)...")
        devices = await panel.scan_raw(scan_timeout=scan_timeout)
        if devices:
            print(f"\nFound {len(devices)} BLE device(s):")
            for d in devices:
                print(f"  {d['name']}  [{d['address']}]  RSSI: {d.get('rssi', 'N/A')}")
            print("\nIf your panel appears above but 'scan' (without --raw) finds nothing,")
            print("its BLE name doesn't contain 'LED'. Set the device address manually")
            print("in Settings, or set Device Name Filter to match your panel's name.")
            return 0
        print("No BLE devices found at all. Check:")
        print("  1. Is Bluetooth enabled on this PC?")
        print("  2. Is the panel powered on and in pairing mode?")
        print("  3. Is the panel already connected to another device (phone app)?")
        return 1

    print(f"Scanning for iPixel devices ({scan_timeout}s)...")
    devices = await panel.scan(scan_timeout=scan_timeout)
    if devices:
        print(f"\nFound {len(devices)} device(s):")
        for d in devices:
            print(f"  {d['name']}  [{d['address']}]  RSSI: {d.get('rssi', 'N/A')}")
        return 0
    print("No devices found. Make sure your panel is powered on and in pairing mode.")
    return 1


async def _cmd_test(action: str, params: list[str]) -> int:
    """Test a panel action."""
    from ipixel_twitch.config.store import ConfigStore
    from ipixel_twitch.core.engine import Engine

    # Parse params
    parsed_params: dict[str, str] = {}
    for p in params:
        if "=" in p:
            k, v = p.split("=", 1)
            parsed_params[k] = v

    store = ConfigStore()
    async with store:
        engine = Engine(store)
        await engine.load_config()
        engine.panel = None  # Will be created on start

        from ipixel_twitch.panel.controller import PanelController

        engine.panel = PanelController(engine.config.panel)
        connected = await engine.panel.connect()
        if not connected:
            print("Failed to connect to panel. Run 'ipixel-twitch scan' first.")
            return 1

        print(f"Connected! Testing action: {action} {parsed_params}")
        try:
            ok = await engine.trigger_test_action(action, **parsed_params)
            if ok:
                # Wait a moment for the action to execute
                await asyncio.sleep(3.0)
                print("Action triggered successfully")
                return 0
            print("Failed to queue action")
            return 1
        finally:
            await engine.panel.disconnect()


async def _cmd_rewards() -> int:
    """List Twitch channel point rewards."""
    from ipixel_twitch.config.store import ConfigStore
    from ipixel_twitch.twitch.bot import TwitchBot

    store = ConfigStore()
    async with store:
        config = await store.load_config()
        if not config.twitch.channel_name or not config.twitch.bot_token:
            print("Twitch not configured. Set channel_name and bot_token first.")
            print("Run the GUI (ipixel-twitch) and go to Settings.")
            return 1

        bot = TwitchBot(config.twitch, on_redemption=lambda e: asyncio.sleep(0))
        rewards = await bot.list_rewards()
        if rewards:
            print(f"Found {len(rewards)} reward(s) on @{config.twitch.channel_name}:")
            for r in rewards:
                enabled = "enabled" if r.get("is_enabled") else "disabled"
                cost = r.get("cost", "?")
                print(f"  [{r.get('id')}] {r.get('title')} (cost: {cost}, {enabled})")
            return 0
        print("No rewards found. Check your token has 'channel:read:redemptions' scope.")
        return 1


async def _run_headless(args: argparse.Namespace) -> int:
    """Run in headless (console) mode."""
    from ipixel_twitch.config.store import ConfigStore
    from ipixel_twitch.core.engine import Engine

    store = ConfigStore(db_path=args.config_db)
    async with store:
        engine = Engine(store)

        def on_log(msg: str) -> None:
            print(f"[engine] {msg}")

        engine._on_log = on_log

        await engine.start()
        print("Engine running in headless mode. Press Ctrl+C to stop.")
        shutdown_event = asyncio.Event()
        try:
            await shutdown_event.wait()
        except asyncio.CancelledError:
            pass
        finally:
            await engine.stop()
    return 0


def main() -> int:
    """Main entry point."""
    parser = build_parser()
    args = parser.parse_args()

    # Setup logging
    from ipixel_twitch.utils.logging import get_default_log_path, setup_logging

    setup_logging(level=args.log_level, log_file=get_default_log_path())

    # Handle subcommands
    if args.command == "scan":
        return asyncio.run(_cmd_scan(args.timeout, raw=args.raw))
    elif args.command == "test":
        return asyncio.run(_cmd_test(args.action, args.param))
    elif args.command == "rewards":
        return asyncio.run(_cmd_rewards())

    # GUI mode (default) or headless
    if args.headless:
        try:
            return asyncio.run(_run_headless(args))
        except KeyboardInterrupt:
            return 0

    # GUI mode
    from ipixel_twitch.config.store import ConfigStore
    from ipixel_twitch.core.engine import Engine
    from ipixel_twitch.gui.app import GuiApp

    store = ConfigStore(db_path=args.config_db)

    # ConfigStore needs to be connected in the async loop; we handle this
    # by connecting lazily. For the GUI, we connect in the engine thread.
    async def _init_store() -> None:
        await store.connect()

    engine = Engine(store)

    # Pre-connect the store
    try:
        asyncio.run(_init_store())
    except Exception as e:
        logger.error("Failed to initialize config store: %s", e)
        return 1

    app = GuiApp(engine)
    try:
        app.run()
    except Exception:
        # In --windowed mode there's no console, so show errors visibly
        import traceback

        error_msg = traceback.format_exc()
        logger.error("Fatal error in GUI: %s", error_msg)
        try:
            import tkinter.messagebox

            tkinter.messagebox.showerror(
                "iPixel Twitch - Fatal Error",
                f"An unexpected error occurred:\n\n{error_msg}\n\n"
                f"Check the log file for details.",
            )
        except Exception:
            pass
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
