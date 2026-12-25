"""Tests for the action queue and router."""

import asyncio

import pytest

from ipixel_twitch.config.models import (
    ActionConfig,
    ActionType,
    AppConfig,
    RewardMapping,
)
from ipixel_twitch.core.queue import ActionQueue, QueuedAction
from ipixel_twitch.core.router import (
    ActionRouter,
    CooldownTracker,
    RedemptionEvent,
)


class TestCooldownTracker:
    def test_no_cooldown_allows_immediately(self):
        tracker = CooldownTracker()
        assert tracker.check_and_update("r1", "user", 0.0) is True
        assert tracker.check_and_update("r1", "user", 0.0) is True

    def test_cooldown_blocks_second_attempt(self):
        tracker = CooldownTracker()
        assert tracker.check_and_update("r1", "user", 60.0) is True
        assert tracker.check_and_update("r1", "user", 60.0) is False

    def test_cooldown_is_per_user(self):
        tracker = CooldownTracker()
        assert tracker.check_and_update("r1", "alice", 60.0) is True
        assert tracker.check_and_update("r1", "bob", 60.0) is True
        assert tracker.check_and_update("r1", "alice", 60.0) is False

    def test_cooldown_is_per_reward(self):
        tracker = CooldownTracker()
        assert tracker.check_and_update("r1", "alice", 60.0) is True
        assert tracker.check_and_update("r2", "alice", 60.0) is True

    def test_reset_clears_cooldowns(self):
        tracker = CooldownTracker()
        tracker.check_and_update("r1", "alice", 60.0)
        tracker.reset()
        assert tracker.check_and_update("r1", "alice", 60.0) is True


class TestActionQueue:
    async def test_enqueue_and_process(self):
        results = []
        queue = ActionQueue(global_cooldown=0.0)

        async def make_action(n):
            results.append(n)

        await queue.start()
        await queue.enqueue(lambda: make_action(1), description="test-1")
        await queue.enqueue(lambda: make_action(2), description="test-2")

        # Wait for processing
        await asyncio.sleep(0.5)
        await queue.stop()

        assert results == [1, 2]

    async def test_priority_ordering(self):
        results = []
        queue = ActionQueue(global_cooldown=0.0)

        async def make_action(n):
            results.append(n)

        await queue.start()
        # Enqueue low priority first, high priority second
        await queue.enqueue(lambda: make_action("low"), priority=10)
        await queue.enqueue(lambda: make_action("high"), priority=0)

        await asyncio.sleep(0.5)
        await queue.stop()

        # High priority should execute first
        assert results[0] == "high"

    async def test_queue_full_returns_false(self):
        queue = ActionQueue(global_cooldown=0.0, max_size=2)

        async def noop():
            pass

        # Don't start the queue so nothing gets processed
        await queue.enqueue(lambda: noop(), description="a")
        await queue.enqueue(lambda: noop(), description="b")
        result = await queue.enqueue(lambda: noop(), description="c")
        assert result is False

    async def test_rate_limiting(self):
        import time

        timestamps = []
        queue = ActionQueue(global_cooldown=0.3)

        async def record():
            timestamps.append(time.monotonic())

        await queue.start()
        for i in range(3):
            await queue.enqueue(lambda: record(), description=f"action-{i}")

        await asyncio.sleep(1.5)
        await queue.stop()

        assert len(timestamps) == 3
        # Check spacing between actions
        for i in range(1, len(timestamps)):
            gap = timestamps[i] - timestamps[i - 1]
            assert gap >= 0.25  # allow some tolerance


class TestActionRouter:
    def _make_router(self, config: AppConfig) -> ActionRouter:
        queue = ActionQueue(global_cooldown=0.0)

        class FakeExecutor:
            async def execute(self, action, *, username="", message=""):
                pass

        return ActionRouter(config, queue, executor_factory=lambda: FakeExecutor())

    async def test_routes_matching_redemption(self):
        config = AppConfig(
            rewards=[
                RewardMapping(
                    reward_id="r1",
                    reward_name="Shout Out",
                    actions=[ActionConfig(type=ActionType.SEND_USERNAME)],
                )
            ]
        )
        router = self._make_router(config)
        await router.queue.start()

        event = RedemptionEvent(
            reward_id="r1",
            reward_name="Shout Out",
            username="viewer1",
            user_id="u1",
        )
        result = await router.handle_redemption(event)
        assert result is True
        await router.queue.stop()

    async def test_ignores_unknown_reward(self):
        config = AppConfig(rewards=[])
        router = self._make_router(config)

        event = RedemptionEvent(
            reward_id="unknown",
            reward_name="Unknown",
            username="viewer1",
            user_id="u1",
        )
        result = await router.handle_redemption(event)
        assert result is False

    async def test_ignores_disabled_reward(self):
        config = AppConfig(
            rewards=[
                RewardMapping(
                    reward_id="r1",
                    reward_name="Disabled",
                    enabled=False,
                    actions=[ActionConfig(type=ActionType.CLEAR)],
                )
            ]
        )
        router = self._make_router(config)

        event = RedemptionEvent(
            reward_id="r1",
            reward_name="Disabled",
            username="viewer1",
            user_id="u1",
        )
        result = await router.handle_redemption(event)
        assert result is False

    async def test_require_message_filter(self):
        config = AppConfig(
            rewards=[
                RewardMapping(
                    reward_id="r1",
                    reward_name="Message Required",
                    require_message=True,
                    actions=[ActionConfig(type=ActionType.SEND_MESSAGE)],
                )
            ]
        )
        router = self._make_router(config)
        await router.queue.start()

        # No message -> should not trigger
        event_no_msg = RedemptionEvent(
            reward_id="r1",
            reward_name="Message Required",
            username="viewer1",
            user_id="u1",
            message="",
        )
        assert await router.handle_redemption(event_no_msg) is False

        # With message -> should trigger
        event_with_msg = RedemptionEvent(
            reward_id="r1",
            reward_name="Message Required",
            username="viewer1",
            user_id="u1",
            message="Hello!",
        )
        assert await router.handle_redemption(event_with_msg) is True
        await router.queue.stop()

    async def test_per_user_cooldown(self):
        config = AppConfig(
            rewards=[
                RewardMapping(
                    reward_id="r1",
                    reward_name="Cooldown Test",
                    cooldown_seconds=60.0,
                    actions=[ActionConfig(type=ActionType.CLEAR)],
                )
            ]
        )
        router = self._make_router(config)
        await router.queue.start()

        event = RedemptionEvent(
            reward_id="r1",
            reward_name="Cooldown Test",
            username="viewer1",
            user_id="u1",
        )
        assert await router.handle_redemption(event) is True
        # Second redemption immediately after -> blocked by cooldown
        assert await router.handle_redemption(event) is False
        await router.queue.stop()
