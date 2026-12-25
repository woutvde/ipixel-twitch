"""Tests for config models and store."""

import pytest

from ipixel_twitch.config.models import (
    ActionConfig,
    ActionType,
    AppConfig,
    PanelConfig,
    RewardMapping,
    TwitchConfig,
)
from ipixel_twitch.config.store import ConfigStore


class TestConfigModels:
    def test_default_app_config(self):
        config = AppConfig()
        assert config.twitch.channel_name == ""
        assert config.panel.default_brightness == 80
        assert config.global_cooldown_seconds == 2.0
        assert config.rewards == []

    def test_reward_mapping_creation(self):
        mapping = RewardMapping(
            reward_id="abc-123",
            reward_name="Shout Out",
            actions=[
                ActionConfig(
                    type=ActionType.SEND_USERNAME,
                    params={"color": "00FF00"},
                )
            ],
            cooldown_seconds=30.0,
        )
        assert mapping.reward_id == "abc-123"
        assert mapping.enabled is True
        assert len(mapping.actions) == 1
        assert mapping.actions[0].type == ActionType.SEND_USERNAME

    def test_find_reward(self):
        config = AppConfig(
            rewards=[
                RewardMapping(reward_id="r1", reward_name="Reward 1"),
                RewardMapping(reward_id="r2", reward_name="Reward 2"),
            ]
        )
        assert config.find_reward("r1") is not None
        assert config.find_reward("r1").reward_name == "Reward 1"
        assert config.find_reward("nonexistent") is None

    def test_action_type_values(self):
        assert ActionType.SEND_TEXT.value == "send_text"
        assert ActionType.EFFECT_RAINBOW.value == "effect_rainbow"
        assert ActionType.SEND_USERNAME.value == "send_username"

    def test_panel_config_brightness_bounds(self):
        config = PanelConfig(default_brightness=50)
        assert config.default_brightness == 50
        with pytest.raises(ValueError):
            PanelConfig(default_brightness=150)

    def test_config_serialization_roundtrip(self):
        original = AppConfig(
            twitch=TwitchConfig(channel_name="mychannel", client_id="cid"),
            panel=PanelConfig(device_address="AA:BB:CC:DD:EE:FF"),
            rewards=[
                RewardMapping(
                    reward_id="r1",
                    reward_name="Test",
                    actions=[
                        ActionConfig(
                            type=ActionType.EFFECT_FLASH,
                            params={"count": 3},
                        )
                    ],
                )
            ],
        )
        data = original.model_dump_json()
        restored = AppConfig.model_validate_json(data)
        assert restored.twitch.channel_name == "mychannel"
        assert restored.panel.device_address == "AA:BB:CC:DD:EE:FF"
        assert len(restored.rewards) == 1
        assert restored.rewards[0].actions[0].type == ActionType.EFFECT_FLASH


class TestConfigStore:
    @pytest.fixture
    async def store(self, tmp_path):
        store = ConfigStore(db_path=tmp_path / "test.db")
        await store.connect()
        yield store
        await store.close()

    async def test_save_and_load_config(self, store):
        config = AppConfig(
            twitch=TwitchConfig(channel_name="testchannel"),
            rewards=[
                RewardMapping(
                    reward_id="r1",
                    reward_name="Test Reward",
                    actions=[ActionConfig(type=ActionType.CLEAR)],
                )
            ],
        )
        await store.save_config(config)
        loaded = await store.load_config()
        assert loaded.twitch.channel_name == "testchannel"
        assert len(loaded.rewards) == 1
        assert loaded.rewards[0].reward_name == "Test Reward"

    async def test_load_empty_config(self, store):
        config = await store.load_config()
        assert isinstance(config, AppConfig)
        assert config.rewards == []

    async def test_load_reward_mappings(self, store):
        config = AppConfig(
            rewards=[
                RewardMapping(reward_id="r1", reward_name="Alpha"),
                RewardMapping(reward_id="r2", reward_name="Beta"),
            ]
        )
        await store.save_config(config)
        mappings = await store.load_reward_mappings()
        assert len(mappings) == 2

    async def test_delete_reward_mapping(self, store):
        config = AppConfig(
            rewards=[RewardMapping(reward_id="r1", reward_name="Test")]
        )
        await store.save_config(config)
        await store.delete_reward_mapping("r1")
        mappings = await store.load_reward_mappings()
        assert len(mappings) == 0
