"""Dialog for creating/editing reward-to-action mappings."""

from __future__ import annotations

import math
from collections.abc import Callable

import customtkinter as ctk

from ipixel_twitch.config.models import ActionConfig, ActionType, RewardMapping

# Preset action templates for common use cases
ACTION_PRESETS: dict[str, tuple[ActionType, dict]] = {
    "Show Username (scroll)": (
        ActionType.SEND_USERNAME,
        {"animation": "scroll_left", "color": "00FF00", "speed": 80},
    ),
    "Show Username (rainbow)": (
        ActionType.SEND_USERNAME,
        {"animation": "scroll_left", "rainbow_mode": 1, "speed": 80},
    ),
    "Show Message": (
        ActionType.SEND_MESSAGE,
        {"animation": "scroll_left", "color": "FFFFFF", "speed": 80},
    ),
    "Rainbow Effect": (ActionType.EFFECT_RAINBOW, {"cycles": 3, "delay": 0.3}),
    "Flash Effect": (ActionType.EFFECT_FLASH, {"count": 5, "color": "FFFFFF"}),
    "Firework Effect": (ActionType.EFFECT_FIREWORK, {"bursts": 3}),
    "Heart Effect": (ActionType.EFFECT_HEART, {"count": 3}),
    "Party Mode": (ActionType.EFFECT_SCROLL_TEXT, {"text": "PARTY!", "color": "FF00FF"}),
    "Set Brightness 100%": (ActionType.SET_BRIGHTNESS, {"level": 100}),
    "Set Brightness 50%": (ActionType.SET_BRIGHTNESS, {"level": 50}),
    "Toggle Fun Mode": (ActionType.SET_FUN_MODE, {"enable": True}),
    "Show Clock": (ActionType.SET_CLOCK_MODE, {"style": 1}),
    "Clear Panel": (ActionType.CLEAR, {}),
    "Power ON": (ActionType.SET_POWER, {"on": True}),
    "Power OFF": (ActionType.SET_POWER, {"on": False}),
}


class RewardEditorDialog(ctk.CTkToplevel):
    """Dialog for creating or editing a reward mapping."""

    def __init__(
        self,
        parent: ctk.CTk,
        reward: RewardMapping | None = None,
        on_save: Callable[[RewardMapping], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self.reward = reward
        self.on_save = on_save
        self._action_rows: list[dict] = []

        self.title("Edit Reward Mapping" if reward else "Add Reward Mapping")
        self.geometry("600x500")
        self.resizable(False, False)

        # Make modal
        self.transient(parent)
        self.grab_set()

        self._build()
        if reward:
            self._load_reward(reward)

    def _build(self) -> None:
        main = ctk.CTkScrollableFrame(self)
        main.pack(fill="both", expand=True, padx=15, pady=15)

        # --- Reward info ---
        info_frame = ctk.CTkFrame(main)
        info_frame.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(
            info_frame, text="Reward Info", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(anchor="w", padx=10, pady=(10, 5))

        row = ctk.CTkFrame(info_frame, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(row, text="Reward Name:", width=120, anchor="w").pack(side="left")
        self.entry_name = ctk.CTkEntry(row, width=350, placeholder_text="e.g. Shout Out")
        self.entry_name.pack(side="left", padx=5)

        row = ctk.CTkFrame(info_frame, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(row, text="Reward ID:", width=120, anchor="w").pack(side="left")
        self.entry_id = ctk.CTkEntry(
            row, width=350, placeholder_text="Twitch reward UUID (from API)"
        )
        self.entry_id.pack(side="left", padx=5)

        row = ctk.CTkFrame(info_frame, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(row, text="Cooldown (sec):", width=120, anchor="w").pack(side="left")
        self.entry_cooldown = ctk.CTkEntry(row, width=100)
        self.entry_cooldown.pack(side="left", padx=5)
        self.entry_cooldown.insert(0, "0")

        self.var_require_message = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            info_frame,
            text="Require user message input",
            variable=self.var_require_message,
        ).pack(anchor="w", padx=10, pady=5)

        self.var_enabled = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            info_frame, text="Enabled", variable=self.var_enabled
        ).pack(anchor="w", padx=10, pady=(0, 10))

        self.error_label = ctk.CTkLabel(
            info_frame, text="", text_color="#FF6B6B", wraplength=520
        )

        # --- Actions ---
        actions_frame = ctk.CTkFrame(main)
        actions_frame.pack(fill="both", expand=True, pady=(0, 10))

        header = ctk.CTkFrame(actions_frame, fg_color="transparent")
        header.pack(fill="x", padx=10, pady=(10, 5))
        ctk.CTkLabel(
            header, text="Actions", font=ctk.CTkFont(size=14, weight="bold")
        ).pack(side="left")
        ctk.CTkButton(
            header, text="+ Add Action", command=self._add_action_row, width=100
        ).pack(side="right")

        # Preset dropdown
        preset_frame = ctk.CTkFrame(actions_frame, fg_color="transparent")
        preset_frame.pack(fill="x", padx=10, pady=5)
        ctk.CTkLabel(preset_frame, text="Quick add:").pack(side="left", padx=5)
        self.preset_var = ctk.StringVar(value=list(ACTION_PRESETS.keys())[0])
        self.preset_menu = ctk.CTkOptionMenu(
            preset_frame,
            values=list(ACTION_PRESETS.keys()),
            variable=self.preset_var,
            width=200,
        )
        self.preset_menu.pack(side="left", padx=5)
        ctk.CTkButton(
            preset_frame, text="Add Preset", command=self._add_preset, width=80
        ).pack(side="left", padx=5)

        # Actions list
        self.actions_scroll = ctk.CTkScrollableFrame(actions_frame, height=200)
        self.actions_scroll.pack(fill="both", expand=True, padx=10, pady=5)

        # --- Buttons ---
        btn_frame = ctk.CTkFrame(main, fg_color="transparent")
        btn_frame.pack(fill="x", pady=10)

        ctk.CTkButton(btn_frame, text="Save", command=self._on_save, width=120).pack(
            side="right", padx=5
        )
        ctk.CTkButton(
            btn_frame,
            text="Cancel",
            command=self.destroy,
            width=120,
            fg_color="gray30",
        ).pack(side="right", padx=5)

    def _add_action_row(
        self, action_type: ActionType | None = None, params: dict | None = None
    ) -> None:
        """Add an action configuration row."""
        frame = ctk.CTkFrame(self.actions_scroll)
        frame.pack(fill="x", padx=5, pady=3)

        type_var = ctk.StringVar(
            value=action_type.value if action_type else ActionType.SEND_TEXT.value
        )
        type_menu = ctk.CTkOptionMenu(
            frame,
            values=[t.value for t in ActionType],
            variable=type_var,
            width=180,
        )
        type_menu.pack(side="left", padx=5, pady=5)

        params_entry = ctk.CTkEntry(
            frame,
            width=250,
            placeholder_text='Params JSON e.g. {"color": "FF0000"}',
        )
        params_entry.pack(side="left", padx=5, pady=5, fill="x", expand=True)
        if params:
            import json

            params_entry.insert(0, json.dumps(params))

        duration_entry = ctk.CTkEntry(
            frame, width=80, placeholder_text="Duration (s)"
        )
        duration_entry.pack(side="left", padx=5, pady=5)

        ctk.CTkButton(
            frame,
            text="X",
            width=30,
            fg_color="gray30",
            command=lambda f=frame: self._remove_action_row(f),
        ).pack(side="left", padx=5, pady=5)

        self._action_rows.append(
            {
                "frame": frame,
                "type_var": type_var,
                "params_entry": params_entry,
                "duration_entry": duration_entry,
            }
        )

    def _remove_action_row(self, frame: ctk.CTkFrame) -> None:
        """Remove an action row."""
        frame.destroy()
        self._action_rows = [r for r in self._action_rows if r["frame"] != frame]

    def _add_preset(self) -> None:
        """Add an action from the selected preset."""
        preset_name = self.preset_var.get()
        if preset_name in ACTION_PRESETS:
            action_type, params = ACTION_PRESETS[preset_name]
            self._add_action_row(action_type, params)

    def _load_reward(self, reward: RewardMapping) -> None:
        """Load an existing reward into the form."""
        self.entry_name.delete(0, "end")
        self.entry_name.insert(0, reward.reward_name)
        self.entry_id.delete(0, "end")
        self.entry_id.insert(0, reward.reward_id)
        self.entry_cooldown.delete(0, "end")
        self.entry_cooldown.insert(0, str(reward.cooldown_seconds))
        self.var_require_message.set(reward.require_message)
        self.var_enabled.set(reward.enabled)

        for action in reward.actions:
            self._add_action_row(action.type, action.params)
            if action.duration_seconds is not None:
                self._action_rows[-1]["duration_entry"].insert(
                    0, str(action.duration_seconds)
                )

    def _show_error(self, message: str) -> None:
        self.error_label.configure(text=message)
        if not self.error_label.winfo_manager():
            self.error_label.pack(fill="x", padx=10, pady=(0, 10))

    def _on_save(self) -> None:
        """Validate and save the reward mapping."""
        import json

        name = self.entry_name.get().strip()
        reward_id = self.entry_id.get().strip()

        if not reward_id:
            self._show_error("Reward ID is required (the Twitch reward UUID).")
            return

        try:
            cooldown = float(self.entry_cooldown.get() or "0")
        except ValueError:
            self._show_error("Cooldown must be a non-negative number.")
            return
        if not math.isfinite(cooldown) or cooldown < 0:
            self._show_error("Cooldown must be a non-negative number.")
            return

        actions: list[ActionConfig] = []
        for index, row in enumerate(self._action_rows, start=1):
            type_str = row["type_var"].get()
            try:
                action_type = ActionType(type_str)
            except ValueError:
                self._show_error(f"Action {index} has an unsupported type.")
                return

            params_text = row["params_entry"].get().strip()
            params: dict = {}
            if params_text:
                try:
                    params = json.loads(params_text)
                except json.JSONDecodeError:
                    self._show_error(f"Action {index} params must be valid JSON.")
                    return
                if not isinstance(params, dict):
                    self._show_error(f"Action {index} params must be a JSON object.")
                    return

            duration_text = row["duration_entry"].get().strip()
            duration: float | None = None
            if duration_text:
                try:
                    duration = float(duration_text)
                except ValueError:
                    self._show_error(f"Action {index} duration must be a number.")
                    return
                if not math.isfinite(duration) or duration < 0:
                    self._show_error(
                        f"Action {index} duration must be a non-negative number."
                    )
                    return

            actions.append(
                ActionConfig(type=action_type, params=params, duration_seconds=duration)
            )

        reward = RewardMapping(
            reward_id=reward_id,
            reward_name=name,
            enabled=self.var_enabled.get(),
            actions=actions,
            cooldown_seconds=cooldown,
            require_message=self.var_require_message.get(),
        )

        if self.on_save:
            self.on_save(reward)
        self.destroy()
