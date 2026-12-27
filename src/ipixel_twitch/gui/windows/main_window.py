"""Main dashboard window for ipixel-twitch."""

from __future__ import annotations

import asyncio
import logging
import math
import queue
from collections.abc import Callable
from concurrent.futures import CancelledError, Future

import customtkinter as ctk

from ipixel_twitch.config.models import AppConfig
from ipixel_twitch.core.engine import Engine, EngineStatus

logger = logging.getLogger(__name__)

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")


class DashboardWindow(ctk.CTk):
    """Main dashboard: status, quick actions, reward mappings, logs."""

    def __init__(
        self,
        engine: Engine,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        super().__init__()
        self.engine = engine
        self.on_close = on_close
        self._log_queue: queue.Queue[str] = queue.Queue()
        self._closing = False

        self.title("iPixel Twitch Dashboard")
        self.geometry("900x700")
        self.minsize(700, 500)

        # Handle window close -> minimize to tray instead
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self._build_layout()
        self._poll_log_queue()

        # Register engine callbacks
        self.engine._on_log = self._on_log_message
        self.engine._on_status = self._on_status_update

    def _build_layout(self) -> None:
        # Top: status bar
        self.status_frame = ctk.CTkFrame(self, height=60)
        self.status_frame.pack(fill="x", padx=10, pady=(10, 5))

        self.title_label = ctk.CTkLabel(
            self.status_frame,
            text="iPixel Twitch",
            font=ctk.CTkFont(size=20, weight="bold"),
        )
        self.title_label.pack(side="left", padx=15, pady=10)

        self.status_indicators = ctk.CTkFrame(self.status_frame, fg_color="transparent")
        self.status_indicators.pack(side="right", padx=15, pady=10)

        self.twitch_status = ctk.CTkLabel(
            self.status_indicators, text="Twitch: --", width=150
        )
        self.twitch_status.pack(side="left", padx=5)

        self.panel_status = ctk.CTkLabel(
            self.status_indicators, text="Panel: --", width=150
        )
        self.panel_status.pack(side="left", padx=5)

        self.queue_status = ctk.CTkLabel(
            self.status_indicators, text="Queue: 0", width=80
        )
        self.queue_status.pack(side="left", padx=5)

        # Middle: notebook with tabs
        self.tabview = ctk.CTkTabview(self)
        self.tabview.pack(fill="both", expand=True, padx=10, pady=5)

        self.tabview.add("Dashboard")
        self.tabview.add("Rewards")
        self.tabview.add("Test Panel")
        self.tabview.add("Settings")
        self.tabview.add("Logs")

        self._build_dashboard_tab()
        self._build_rewards_tab()
        self._build_test_tab()
        self._build_settings_tab()
        self._build_logs_tab()

        # Bottom: control buttons
        self.controls = ctk.CTkFrame(self, height=50)
        self.controls.pack(fill="x", padx=10, pady=(5, 10))

        self.btn_start = ctk.CTkButton(
            self.controls, text="Start", command=self._on_start_click, width=120
        )
        self.btn_start.pack(side="left", padx=5, pady=8)

        self.btn_stop = ctk.CTkButton(
            self.controls,
            text="Stop",
            command=self._on_stop_click,
            width=120,
            fg_color="gray30",
            hover_color="gray20",
        )
        self.btn_stop.pack(side="left", padx=5, pady=8)
        self.btn_stop.configure(state="disabled")

        self.btn_save = ctk.CTkButton(
            self.controls, text="Save Config", command=self._on_save_click, width=120
        )
        self.btn_save.pack(side="right", padx=5, pady=8)

    # --- Tab builders ---

    def _build_dashboard_tab(self) -> None:
        tab = self.tabview.tab("Dashboard")

        # Stats row
        stats = ctk.CTkFrame(tab, fg_color="transparent")
        stats.pack(fill="x", padx=10, pady=10)

        self.stat_processed = self._make_stat_card(stats, "Actions Processed", "0")
        self.stat_processed.pack(side="left", padx=5, expand=True, fill="x")

        self.stat_failed = self._make_stat_card(stats, "Failed", "0")
        self.stat_failed.pack(side="left", padx=5, expand=True, fill="x")

        self.stat_last = self._make_stat_card(stats, "Last Action", "--")
        self.stat_last.pack(side="left", padx=5, expand=True, fill="x")

        # Quick info
        info = ctk.CTkFrame(tab)
        info.pack(fill="both", expand=True, padx=10, pady=10)

        ctk.CTkLabel(
            info, text="Quick Start", font=ctk.CTkFont(size=16, weight="bold")
        ).pack(anchor="w", padx=15, pady=(15, 5))

        tips = (
            "1. Go to Settings and enter your Twitch credentials\n"
            "2. Click 'Scan for Panel' to find your iPixel device\n"
            "3. Go to Rewards and map channel point rewards to actions\n"
            "4. Click Start to begin listening for redemptions\n\n"
            "Viewers redeem channel points on your stream and the\n"
            "panel lights up with effects, their name, or messages!"
        )
        ctk.CTkLabel(info, text=tips, justify="left").pack(anchor="w", padx=15, pady=5)

    def _make_stat_card(
        self, parent: ctk.CTkFrame, title: str, value: str
    ) -> ctk.CTkFrame:
        card = ctk.CTkFrame(parent)
        ctk.CTkLabel(card, text=title, font=ctk.CTkFont(size=12)).pack(pady=(10, 0))
        value_label = ctk.CTkLabel(
            card, text=value, font=ctk.CTkFont(size=24, weight="bold")
        )
        value_label.pack(pady=(0, 10))
        card._value_label = value_label  # type: ignore[attr-defined]
        return card

    def _build_rewards_tab(self) -> None:
        tab = self.tabview.tab("Rewards")

        toolbar = ctk.CTkFrame(tab, fg_color="transparent")
        toolbar.pack(fill="x", padx=10, pady=5)

        ctk.CTkButton(
            toolbar, text="+ Add Mapping", command=self._on_add_reward, width=120
        ).pack(side="left", padx=5)
        ctk.CTkButton(
            toolbar, text="Fetch from Twitch", command=self._on_fetch_rewards, width=140
        ).pack(side="left", padx=5)
        ctk.CTkButton(
            toolbar, text="Remove Selected", command=self._on_remove_reward, width=140
        ).pack(side="left", padx=5)

        # Scrollable list of reward mappings
        self.rewards_scroll = ctk.CTkScrollableFrame(tab, label_text="Reward Mappings")
        self.rewards_scroll.pack(fill="both", expand=True, padx=10, pady=5)

        self._reward_rows: list[dict] = []

    def _build_test_tab(self) -> None:
        tab = self.tabview.tab("Test Panel")

        ctk.CTkLabel(
            tab,
            text="Test Panel Actions",
            font=ctk.CTkFont(size=16, weight="bold"),
        ).pack(anchor="w", padx=15, pady=(15, 5))

        ctk.CTkLabel(
            tab,
            text="Trigger actions manually to test your panel connection.",
        ).pack(anchor="w", padx=15, pady=(0, 10))

        # Text input row
        text_frame = ctk.CTkFrame(tab, fg_color="transparent")
        text_frame.pack(fill="x", padx=15, pady=5)

        ctk.CTkLabel(text_frame, text="Text:").pack(side="left", padx=5)
        self.test_text_entry = ctk.CTkEntry(
            text_frame, placeholder_text="Hello, Twitch!", width=300
        )
        self.test_text_entry.pack(side="left", padx=5)
        self.test_text_entry.insert(0, "Hello, Twitch!")

        ctk.CTkButton(
            text_frame,
            text="Send Text",
            command=lambda: self._on_test_action(
                "send_text", text=self.test_text_entry.get()
            ),
            width=100,
        ).pack(side="left", padx=5)

        ctk.CTkButton(
            text_frame,
            text="Send Username",
            command=lambda: self._on_test_action(
                "send_username", username=self.test_text_entry.get() or "TestUser"
            ),
            width=120,
        ).pack(side="left", padx=5)

        # Effects grid
        effects_frame = ctk.CTkFrame(tab)
        effects_frame.pack(fill="x", padx=15, pady=10)

        ctk.CTkLabel(
            effects_frame, text="Effects", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(anchor="w", padx=10, pady=(10, 5))

        effects_grid = ctk.CTkFrame(effects_frame, fg_color="transparent")
        effects_grid.pack(fill="x", padx=10, pady=5)

        effects = [
            ("Rainbow", "effect_rainbow", {}),
            ("Flash", "effect_flash", {}),
            ("Firework", "effect_firework", {}),
            ("Heart", "effect_heart", {}),
            ("Party", "effect_scroll_text", {"text": "PARTY!", "color": "FF00FF"}),
        ]
        for i, (label, action, params) in enumerate(effects):
            ctk.CTkButton(
                effects_grid,
                text=label,
                command=lambda a=action, p=params: self._on_test_action(a, **p),
                width=100,
            ).grid(row=i // 3, column=i % 3, padx=5, pady=5)

        # Panel controls
        controls_frame = ctk.CTkFrame(tab)
        controls_frame.pack(fill="x", padx=15, pady=10)

        ctk.CTkLabel(
            controls_frame,
            text="Panel Controls",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", padx=10, pady=(10, 5))

        controls_grid = ctk.CTkFrame(controls_frame, fg_color="transparent")
        controls_grid.pack(fill="x", padx=10, pady=5)

        panel_actions = [
            ("Clear", "clear"),
            ("Power ON", "set_power"),
            ("Power OFF", "set_power_off"),
            ("Fun Mode", "set_fun_mode"),
            ("Clock", "set_clock_mode"),
            ("Brightness 50%", "set_brightness_50"),
            ("Brightness 100%", "set_brightness_100"),
        ]
        for i, (label, action) in enumerate(panel_actions):
            ctk.CTkButton(
                controls_grid,
                text=label,
                command=lambda a=action: self._on_test_panel_action(a),
                width=120,
            ).grid(row=i // 4, column=i % 4, padx=5, pady=5)

    def _build_settings_tab(self) -> None:
        tab = self.tabview.tab("Settings")

        scroll = ctk.CTkScrollableFrame(tab)
        scroll.pack(fill="both", expand=True, padx=10, pady=10)

        # --- Twitch Settings ---
        twitch_frame = ctk.CTkFrame(scroll)
        twitch_frame.pack(fill="x", padx=5, pady=5)

        ctk.CTkLabel(
            twitch_frame,
            text="Twitch Settings",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", padx=10, pady=(10, 5))

        self._add_setting_row(twitch_frame, "Channel Name", "twitch_channel")
        self._add_setting_row(twitch_frame, "Client ID", "twitch_client_id")
        self._add_setting_row(twitch_frame, "Client Secret", "twitch_client_secret", show="*")
        self._add_setting_row(twitch_frame, "Bot Token (OAuth)", "twitch_bot_token", show="*")
        self._add_setting_row(twitch_frame, "Bot Username", "twitch_bot_nick")

        # --- Panel Settings ---
        panel_frame = ctk.CTkFrame(scroll)
        panel_frame.pack(fill="x", padx=5, pady=5)

        ctk.CTkLabel(
            panel_frame,
            text="Panel Settings",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", padx=10, pady=(10, 5))

        self._add_setting_row(panel_frame, "Device Address (blank=auto)", "panel_address")
        self._add_setting_row(panel_frame, "Device Name Filter", "panel_name")
        self._add_setting_row(panel_frame, "Default Brightness (0-100)", "panel_brightness")

        scan_frame = ctk.CTkFrame(panel_frame, fg_color="transparent")
        scan_frame.pack(fill="x", padx=10, pady=5)
        ctk.CTkButton(
            scan_frame, text="Scan for Panel", command=self._on_scan_panel, width=140
        ).pack(side="left", padx=5)
        self.scan_result_label = ctk.CTkLabel(scan_frame, text="")
        self.scan_result_label.pack(side="left", padx=10)

        # --- General Settings ---
        general_frame = ctk.CTkFrame(scroll)
        general_frame.pack(fill="x", padx=5, pady=5)

        ctk.CTkLabel(
            general_frame,
            text="General",
            font=ctk.CTkFont(size=14, weight="bold"),
        ).pack(anchor="w", padx=10, pady=(10, 5))

        self._add_setting_row(general_frame, "Global Cooldown (seconds)", "global_cooldown")
        self._add_setting_row(general_frame, "Queue Max Size", "queue_max_size")

        self.start_minimized_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            general_frame,
            text="Start minimized to tray",
            variable=self.start_minimized_var,
        ).pack(anchor="w", padx=10, pady=5)

        # Load current config into fields
        self._load_config_into_fields()

    def _add_setting_row(
        self, parent: ctk.CTkFrame, label: str, key: str, show: str | None = None
    ) -> None:
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(row, text=label, width=200, anchor="w").pack(side="left")
        entry = ctk.CTkEntry(row, width=300, show=show) if show else ctk.CTkEntry(row, width=300)
        entry.pack(side="left", padx=5)
        setattr(self, f"entry_{key}", entry)

    def _build_logs_tab(self) -> None:
        tab = self.tabview.tab("Logs")

        toolbar = ctk.CTkFrame(tab, fg_color="transparent")
        toolbar.pack(fill="x", padx=10, pady=5)
        ctk.CTkButton(toolbar, text="Clear Logs", command=self._on_clear_logs, width=100).pack(
            side="right", padx=5
        )

        self.logs_text = ctk.CTkTextbox(tab, wrap="word", font=ctk.CTkFont(family="Consolas", size=12))
        self.logs_text.pack(fill="both", expand=True, padx=10, pady=5)
        self.logs_text.configure(state="disabled")

    # --- Config load/save ---

    def _load_config_into_fields(self) -> None:
        """Populate settings fields from current config."""
        config = self.engine.config
        field_map = {
            "twitch_channel": config.twitch.channel_name,
            "twitch_client_id": config.twitch.client_id,
            "twitch_client_secret": config.twitch.client_secret,
            "twitch_bot_token": config.twitch.bot_token,
            "twitch_bot_nick": config.twitch.bot_nick,
            "panel_address": config.panel.device_address,
            "panel_name": config.panel.device_name,
            "panel_brightness": str(config.panel.default_brightness),
            "global_cooldown": str(config.global_cooldown_seconds),
            "queue_max_size": str(config.queue_max_size),
        }
        for key, value in field_map.items():
            entry = getattr(self, f"entry_{key}", None)
            if entry:
                entry.delete(0, "end")
                entry.insert(0, value)
        self.start_minimized_var.set(config.start_minimized)
        self._refresh_rewards_list()

    def _sync_reward_enabled_states(self) -> None:
        for row in self._reward_rows:
            row["reward"].enabled = row["enabled_var"].get()

    def _collect_config_from_fields(self) -> AppConfig:
        """Build AppConfig from settings fields."""
        self._sync_reward_enabled_states()
        config = self.engine.config.model_copy(deep=True)

        def get(key: str) -> str:
            entry = getattr(self, f"entry_{key}", None)
            return entry.get().strip() if entry else ""

        config.twitch.channel_name = get("twitch_channel")
        config.twitch.client_id = get("twitch_client_id")
        config.twitch.client_secret = get("twitch_client_secret")
        config.twitch.bot_token = get("twitch_bot_token")
        config.twitch.bot_nick = get("twitch_bot_nick")
        config.panel.device_address = get("panel_address")
        config.panel.device_name = get("panel_name")
        try:
            brightness = int(get("panel_brightness") or "80")
        except ValueError as e:
            raise ValueError("Default brightness must be an integer from 0 to 100.") from e
        if not 0 <= brightness <= 100:
            raise ValueError("Default brightness must be an integer from 0 to 100.")
        config.panel.default_brightness = brightness

        try:
            global_cooldown = float(get("global_cooldown") or "2.0")
        except ValueError as e:
            raise ValueError("Global cooldown must be a non-negative number.") from e
        if not math.isfinite(global_cooldown) or global_cooldown < 0:
            raise ValueError("Global cooldown must be a non-negative number.")
        config.global_cooldown_seconds = global_cooldown

        try:
            queue_max_size = int(get("queue_max_size") or "50")
        except ValueError as e:
            raise ValueError("Queue max size must be a positive integer.") from e
        if queue_max_size <= 0:
            raise ValueError("Queue max size must be a positive integer.")
        config.queue_max_size = queue_max_size
        config.start_minimized = self.start_minimized_var.get()
        return config

    def _refresh_rewards_list(self) -> None:
        """Rebuild the rewards list UI from config."""
        for row in self._reward_rows:
            row["frame"].destroy()
        self._reward_rows.clear()

        for reward in self.engine.config.rewards:
            self._add_reward_row(reward)

    def _add_reward_row(self, reward: object) -> None:
        """Add a single reward mapping row to the UI."""

        r = reward  # type: RewardMapping
        frame = ctk.CTkFrame(self.rewards_scroll)
        frame.pack(fill="x", padx=5, pady=3)

        var_enabled = ctk.BooleanVar(value=r.enabled)
        cb = ctk.CTkCheckBox(frame, text="Enabled", variable=var_enabled, width=90)
        cb.pack(side="left", padx=5)

        var_selected = ctk.BooleanVar(value=False)
        select = ctk.CTkCheckBox(frame, text="Select", variable=var_selected, width=80)
        select.pack(side="right", padx=5)

        info = ctk.CTkLabel(
            frame,
            text=f"{r.reward_name or r.reward_id}\n"
            f"  ID: {r.reward_id}\n"
            f"  Actions: {len(r.actions)} | Cooldown: {r.cooldown_seconds}s",
            justify="left",
            anchor="w",
        )
        info.pack(side="left", padx=10, fill="x", expand=True)

        row = {
            "frame": frame,
            "reward": r,
            "enabled_var": var_enabled,
            "selected_var": var_selected,
        }
        self._reward_rows.append(row)

    # --- Event handlers ---

    def _on_add_reward(self) -> None:
        """Open dialog to add a new reward mapping."""
        from ipixel_twitch.gui.windows.reward_editor import RewardEditorDialog

        dialog = RewardEditorDialog(self, on_save=self._on_reward_saved)
        dialog.focus()

    def _on_reward_saved(self, reward: object) -> None:
        """Handle a saved reward mapping from the editor."""

        r = reward  # type: RewardMapping
        self._sync_reward_enabled_states()
        config = self.engine.config
        # Replace if exists, else append
        existing = config.find_reward(r.reward_id)
        if existing:
            config.rewards.remove(existing)
        config.rewards.append(r)
        self._refresh_rewards_list()
        self._log_msg(f"Reward mapping saved: {r.reward_name or r.reward_id}")

    def _on_remove_reward(self) -> None:
        """Remove the first selected reward."""
        config = self.engine.config
        for row in list(self._reward_rows):
            if row["selected_var"].get():
                r = row["reward"]
                if r in config.rewards:
                    config.rewards.remove(r)
                row["frame"].destroy()
                self._reward_rows.remove(row)
                self._log_msg(f"Removed reward: {r.reward_name}")
                break
        else:
            self._log_msg("Select a reward mapping to remove.")

    def _on_fetch_rewards(self) -> None:
        """Fetch reward list from Twitch API."""
        self._log_msg("Fetching rewards from Twitch...")

        async def _fetch() -> None:
            from ipixel_twitch.twitch.bot import TwitchBot

            config = self._collect_config_from_fields()
            bot = TwitchBot(config.twitch, on_redemption=lambda e: asyncio.sleep(0))
            try:
                rewards = await bot.list_rewards()
                if rewards:
                    self._log_msg(f"Found {len(rewards)} rewards on Twitch")
                    for r in rewards:
                        self._log_msg(f"  - {r.get('title', '?')} (ID: {r.get('id', '?')})")
                else:
                    self._log_msg("No rewards found. Check your token scopes.")
            except Exception as e:
                self._log_msg(f"Failed to fetch rewards: {e}")

        self._dispatch(_fetch())

    def _on_scan_panel(self) -> None:
        """Scan for BLE panel devices."""
        self.scan_result_label.configure(text="Scanning...")

        async def _scan() -> None:
            from ipixel_twitch.config.models import PanelConfig
            from ipixel_twitch.panel.controller import PanelController

            panel = PanelController(PanelConfig())
            devices = await panel.scan(scan_timeout=5.0)

            def _apply_devices() -> None:
                if devices:
                    text = " | ".join(
                        f"{d['name']} ({d['address']})" for d in devices
                    )
                    self.scan_result_label.configure(text=text)
                    entry = getattr(self, "entry_panel_address", None)
                    if entry:
                        entry.delete(0, "end")
                        entry.insert(0, devices[0]["address"])
                else:
                    self.scan_result_label.configure(text="No devices found")

            self.after(0, _apply_devices)

        self._dispatch(_scan())

    def _on_test_action(self, action_type: str, **params: object) -> None:
        """Trigger a test action via the engine."""
        self._log_msg(f"Test: {action_type} {params}")

        async def _run() -> None:
            queued = await self.engine.trigger_test_action(action_type, **params)
            if not queued:
                self._log_msg(f"Test action could not be queued: {action_type}")

        self._dispatch(_run())

    def _on_test_panel_action(self, action: str) -> None:
        """Handle panel control button clicks."""
        mapping = {
            "clear": ("clear", {}),
            "set_power": ("set_power", {"on": True}),
            "set_power_off": ("set_power", {"on": False}),
            "set_fun_mode": ("set_fun_mode", {"enable": True}),
            "set_clock_mode": ("set_clock_mode", {"style": 1}),
            "set_brightness_50": ("set_brightness", {"level": 50}),
            "set_brightness_100": ("set_brightness", {"level": 100}),
        }
        if action in mapping:
            action_type, params = mapping[action]
            self._on_test_action(action_type, **params)

    def _on_start_click(self) -> None:
        """Start the engine."""
        async def _start() -> None:
            # Save current field values first
            config = self._collect_config_from_fields()
            await self.engine.save_config(config)
            await self.engine.start()

        self._dispatch(_start())

    def _on_stop_click(self) -> None:
        """Stop the engine."""
        async def _stop() -> None:
            await self.engine.stop()

        self._dispatch(_stop())

    def _on_save_click(self) -> None:
        """Save configuration."""
        async def _save() -> None:
            config = self._collect_config_from_fields()
            await self.engine.save_config(config)
            self._log_msg("Configuration saved")

        self._dispatch(_save())

    def _on_clear_logs(self) -> None:
        self.logs_text.configure(state="normal")
        self.logs_text.delete("1.0", "end")
        self.logs_text.configure(state="disabled")

    def _on_close(self) -> None:
        """Handle window close: hide to tray or quit."""
        if self.on_close:
            self.on_close()
        else:
            self.withdraw()

    # --- Engine callbacks ---

    def _on_log_message(self, message: str) -> None:
        """Thread-safe log message handler."""
        self._log_queue.put(message)

    def _log_msg(self, message: str) -> None:
        """Direct log message (from UI thread)."""
        self._log_queue.put(message)

    def _dispatch(self, coro: object) -> None:
        """Dispatch a coroutine to the engine's asyncio loop thread.

        Critical: BLE operations (bleak WinRT backend) require MTA threading.
        The GUI main thread is STA (initialized by tkinter), so running
        bleak operations there fails with 'Thread is configured for Windows
        GUI but callbacks are not working'. All async work must run in the
        engine's loop thread.
        """
        loop = getattr(self.engine, "_loop", None)
        if loop is not None and loop.is_running():
            try:
                future = asyncio.run_coroutine_threadsafe(coro, loop)  # type: ignore[arg-type]
            except RuntimeError:
                close = getattr(coro, "close", None)
                if callable(close):
                    close()
                logger.error("Engine loop is not running, cannot dispatch coroutine")
                self._log_msg("Error: Application event loop is not available.")
                return

            def _on_done(completed: Future[object]) -> None:
                try:
                    completed.result()
                except CancelledError:
                    pass
                except Exception as e:
                    logger.error("Async operation failed: %s", e, exc_info=True)
                    self._log_msg(f"Error: {e}")

            future.add_done_callback(_on_done)
        else:
            close = getattr(coro, "close", None)
            if callable(close):
                close()
            logger.error("Engine loop not available, cannot dispatch coroutine")
            self._log_msg("Error: Application event loop is not available.")

    def _poll_log_queue(self) -> None:
        """Poll the log queue and update the UI (called via after())."""
        if self._closing:
            return
        try:
            while True:
                msg = self._log_queue.get_nowait()
                self.logs_text.configure(state="normal")
                self.logs_text.insert("end", msg + "\n")
                self.logs_text.see("end")
                self.logs_text.configure(state="disabled")
        except queue.Empty:
            pass
        self.after(100, self._poll_log_queue)

    def _on_status_update(self, status: EngineStatus) -> None:
        """Update UI from engine status (thread-safe via after)."""
        self.after(0, self._apply_status, status)

    def _apply_status(self, status: EngineStatus) -> None:
        """Apply status update on the UI thread."""
        self.twitch_status.configure(text=f"Twitch: {status.twitch_status}")
        self.panel_status.configure(text=f"Panel: {status.panel_status}")
        self.queue_status.configure(text=f"Queue: {status.queue_size}")

        self.stat_processed._value_label.configure(text=str(status.actions_processed))  # type: ignore[attr-defined]
        self.stat_failed._value_label.configure(text=str(status.actions_failed))  # type: ignore[attr-defined]
        self.stat_last._value_label.configure(
            text=status.last_action[:30] if status.last_action else "--"
        )  # type: ignore[attr-defined]

        # Update button states
        if status.running:
            self.btn_start.configure(state="disabled")
            self.btn_stop.configure(state="normal")
        else:
            self.btn_start.configure(state="normal")
            self.btn_stop.configure(state="disabled")

    def destroy(self) -> None:
        self._closing = True
        super().destroy()
