"""Utility helpers for ipixel-twitch."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path


def setup_logging(
    level: str = "INFO",
    log_file: Path | str | None = None,
    console: bool = True,
) -> None:
    """Configure application logging."""
    log_level = getattr(logging, level.upper(), logging.INFO)

    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)-8s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    root = logging.getLogger()
    root.setLevel(log_level)
    root.handlers.clear()

    if console and sys.stderr is not None:
        console_handler = logging.StreamHandler(sys.stderr)
        console_handler.setFormatter(formatter)
        root.addHandler(console_handler)

    if log_file:
        path = Path(log_file)
        path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        root.addHandler(file_handler)


def get_default_log_path() -> Path:
    """Return the default log file path."""
    import platform

    if platform.system() == "Windows":
        base = Path.home() / "AppData" / "Local" / "ipixel-twitch"
    else:
        base = Path.home() / ".local" / "share" / "ipixel-twitch"
    base.mkdir(parents=True, exist_ok=True)
    return base / "ipixel-twitch.log"
