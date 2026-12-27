import asyncio

import pytest

from ipixel_twitch.core.engine import Engine


class FailingStore:
    async def load_config(self):
        raise RuntimeError("invalid config")


async def test_failed_start_rolls_back_running_state():
    engine = Engine(FailingStore())

    with pytest.raises(RuntimeError, match="invalid config"):
        await engine.start()

    assert engine.status.running is False
    assert engine.status.twitch_status == "disconnected"
    assert engine.status.panel_status == "disconnected"
    assert engine.queue is None
    assert engine.panel is None


async def test_stop_waits_for_connection_task_cancellation():
    engine = Engine(FailingStore())
    engine._running = True
    engine.status.running = True
    cancelled = asyncio.Event()
    started = asyncio.Event()

    async def pending_connection():
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    task = asyncio.create_task(pending_connection())
    engine._tasks.append(task)
    await started.wait()

    await engine.stop()

    assert cancelled.is_set()
    assert task.done()
    assert engine._tasks == []
