"""Core engine: orchestrates Twitch events, routing, queue, and panel."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable

from ..config.models import AppConfig
from ..config.store import ConfigStore
from ..panel.actions import ActionExecutor
from ..panel.controller import PanelController
from .queue import ActionQueue, QueuedAction
from .router import ActionRouter, RedemptionEvent

logger = logging.getLogger(__name__)


class EngineStatus:
    """Snapshot of engine state for UI consumption."""

    def __init__(self) -> None:
        self.twitch_status = "disconnected"
        self.panel_status = "disconnected"
        self.queue_size = 0
        self.actions_processed = 0
        self.actions_failed = 0
        self.last_action: str = ""
        self.running = False

    def as_dict(self) -> dict[str, object]:
        return {
            "twitch_status": self.twitch_status,
            "panel_status": self.panel_status,
            "queue_size": self.queue_size,
            "actions_processed": self.actions_processed,
            "actions_failed": self.actions_failed,
            "last_action": self.last_action,
            "running": self.running,
        }


class Engine:
    """Main application engine.

    Wires together: config store, panel controller, action queue,
    router, and the Twitch bot. Exposes start/stop and status callbacks
    for the GUI layer.
    """

    def __init__(
        self,
        config_store: ConfigStore,
        *,
        on_status: Callable[[EngineStatus], None] | None = None,
        on_log: Callable[[str], None] | None = None,
    ) -> None:
        self.config_store = config_store
        self.config: AppConfig = AppConfig()
        self.status = EngineStatus()
        self._on_status = on_status or (lambda _: None)
        self._on_log = on_log or (lambda _: None)

        self.panel: PanelController | None = None
        self.queue: ActionQueue | None = None
        self.router: ActionRouter | None = None
        self._twitch_bot: object | None = None
        self._running = False
        self._tasks: list[asyncio.Task[object]] = []

    def _emit_status(self) -> None:
        if self.queue:
            self.status.queue_size = self.queue.size
        self._on_status(self.status)

    def _log(self, message: str) -> None:
        logger.info(message)
        self._on_log(message)

    async def load_config(self) -> AppConfig:
        """Load configuration from the store."""
        self.config = await self.config_store.load_config()
        self._log(f"Config loaded: {len(self.config.rewards)} reward mapping(s)")
        return self.config

    async def save_config(self, config: AppConfig) -> None:
        """Save configuration and hot-reload."""
        self.config = config
        await self.config_store.save_config(config)
        if self.router:
            self.router.update_config(config)
        if self.queue:
            self.queue.update_settings(
                global_cooldown=config.global_cooldown_seconds,
                max_size=config.queue_max_size,
            )
        if self.panel:
            self.panel.config = config.panel
        self._log("Config saved and reloaded")

    async def start(self) -> None:
        """Start the engine: connect panel, start queue, connect Twitch."""
        if self._running:
            return
        self._running = True
        self.status.running = True
        try:
            await self._start()
        except BaseException:
            await self.stop()
            raise

    async def _start(self) -> None:
        await self.load_config()

        # Panel controller
        self.panel = PanelController(
            self.config.panel,
            on_status_change=self._on_panel_status,
        )

        # Action queue
        self.queue = ActionQueue(
            global_cooldown=self.config.global_cooldown_seconds,
            max_size=self.config.queue_max_size,
            on_action_start=self._on_action_start,
            on_action_done=self._on_action_done,
        )
        await self.queue.start()

        # Router
        self.router = ActionRouter(
            self.config,
            self.queue,
            executor_factory=self._make_executor,
        )

        # Connect panel
        if self.config.panel.auto_connect:
            self._tasks.append(asyncio.create_task(self._connect_panel()))

        # Connect Twitch
        if self.config.twitch.channel_name and self.config.twitch.bot_token:
            self._tasks.append(asyncio.create_task(self._connect_twitch()))
        else:
            self._log("Twitch not configured - set channel and token in Settings")
            self.status.twitch_status = "not configured"

        self._emit_status()
        self._log("Engine started")

    async def stop(self) -> None:
        """Stop the engine and all components."""
        if not self._running:
            return
        self._running = False
        self.status.running = False

        tasks = list(self._tasks)
        self._tasks.clear()
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

        if self._twitch_bot:
            try:
                await self._stop_twitch()
            except Exception:
                logger.warning("Error stopping Twitch bot", exc_info=True)
            self._twitch_bot = None

        if self.queue:
            await self.queue.stop()
            self.queue = None

        if self.panel:
            await self.panel.disconnect()
            self.panel = None

        self.status.twitch_status = "disconnected"
        self.status.panel_status = "disconnected"
        self._emit_status()
        self._log("Engine stopped")

    def _make_executor(self) -> ActionExecutor:
        if self.panel is None:
            raise RuntimeError("Panel not initialized")
        return ActionExecutor(self.panel)

    def _on_panel_status(self, status: str) -> None:
        self.status.panel_status = status
        self._emit_status()

    def _on_action_start(self, action: QueuedAction) -> None:
        self.status.last_action = action.description
        self._emit_status()

    def _on_action_done(self, action: QueuedAction, error: Exception | None) -> None:
        if error:
            self.status.actions_failed += 1
        else:
            self.status.actions_processed += 1
        self._emit_status()

    async def _connect_panel(self) -> None:
        """Connect to the panel with retry loop."""
        assert self.panel is not None
        while self._running:
            success = await self.panel.connect()
            if success:
                self._log("Panel connected")
                return
            await asyncio.sleep(self.config.panel.reconnect_interval_seconds)

    async def _connect_twitch(self) -> None:
        """Connect to Twitch EventSub."""
        from ..twitch.bot import TwitchBot

        self.status.twitch_status = "connecting"
        self._emit_status()

        bot = TwitchBot(
            config=self.config.twitch,
            on_redemption=self._on_redemption,
            on_status=self._on_twitch_status,
        )
        self._twitch_bot = bot
        try:
            await bot.start()
        except Exception as e:
            self._log(f"Twitch connection failed: {e}")
            self.status.twitch_status = f"error: {e}"
            self._emit_status()

    async def _stop_twitch(self) -> None:
        if self._twitch_bot:
            await self._twitch_bot.stop()  # type: ignore[attr-defined]

    def _on_twitch_status(self, status: str) -> None:
        self.status.twitch_status = status
        self._emit_status()

    async def _on_redemption(self, event: RedemptionEvent) -> None:
        """Handle an incoming redemption from Twitch."""
        self._log(
            f"Redemption: {event.username} -> {event.reward_name}"
            + (f" (msg: {event.message})" if event.message else "")
        )
        if self.router:
            await self.router.handle_redemption(event)

    # --- Manual actions (for UI testing) ---

    async def trigger_test_action(self, action_type: str, **params: object) -> bool:
        """Manually trigger an action from the UI for testing."""
        from ..config.models import ActionConfig, ActionType

        if not self.queue or not self.panel:
            self._log("Engine not running")
            return False

        try:
            atype = ActionType(action_type)
        except ValueError:
            self._log(f"Unknown action type: {action_type}")
            return False

        action = ActionConfig(type=atype, params=params)

        async def _run() -> None:
            executor = self._make_executor()
            await executor.execute(action, username="test", message="")

        return await self.queue.enqueue(
            _run,
            description=f"TEST: {action_type}",
            username="local",
            priority=0,  # highest priority for manual tests
        )
