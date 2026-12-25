from .actions import ActionExecutor, build_action_executor
from .effects import EffectRunner

__all__ = ["ActionExecutor", "EffectRunner", "build_action_executor"]


def __getattr__(name: str):
    """Lazy import for PanelController to avoid loading pypixelcolor eagerly."""
    if name == "PanelController":
        from .controller import PanelController

        return PanelController
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
