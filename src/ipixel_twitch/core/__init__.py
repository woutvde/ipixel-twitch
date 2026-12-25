from .queue import ActionQueue, QueuedAction
from .router import ActionRouter, CooldownTracker, RedemptionEvent

__all__ = [
    "ActionQueue",
    "QueuedAction",
    "ActionRouter",
    "CooldownTracker",
    "RedemptionEvent",
]


def __getattr__(name: str):
    """Lazy import for Engine to avoid loading pypixelcolor at package import."""
    if name in ("Engine", "EngineStatus"):
        from .engine import Engine, EngineStatus

        return {"Engine": Engine, "EngineStatus": EngineStatus}[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
