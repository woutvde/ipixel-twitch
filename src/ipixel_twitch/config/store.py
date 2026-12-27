"""SQLite-backed configuration store."""

from __future__ import annotations

import contextlib
import json
import logging
import platform
from pathlib import Path

import aiosqlite

from .models import AppConfig

logger = logging.getLogger(__name__)


def _default_db_path() -> Path:
    """Return the platform-appropriate default database path."""
    if platform.system() == "Windows":
        base = Path.home() / "AppData" / "Local" / "ipixel-twitch"
    else:
        base = Path.home() / ".local" / "share" / "ipixel-twitch"
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    if platform.system() != "Windows":
        base.chmod(0o700)
    return base / "config.db"


class ConfigStore:
    """Persistent configuration store using SQLite.

    Stores the full AppConfig as a JSON blob plus individual reward mappings
    as separate rows for easy querying.
    """

    def __init__(self, db_path: Path | str | None = None) -> None:
        self.db_path = Path(db_path) if db_path else _default_db_path()
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        """Open the database and ensure schema exists."""
        if self._conn is not None:
            return
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = await aiosqlite.connect(str(self.db_path))
        self._conn = conn
        try:
            if platform.system() != "Windows":
                self.db_path.chmod(0o600)
            await conn.execute("PRAGMA journal_mode=WAL")
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS app_config (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    data TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
                )
                """
            )
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS reward_mappings (
                    reward_id TEXT PRIMARY KEY,
                    reward_name TEXT NOT NULL DEFAULT '',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    data TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
                )
                """
            )
            await conn.commit()
        except BaseException:
            self._conn = None
            with contextlib.suppress(Exception):
                await conn.close()
            raise
        logger.info("Config store connected: %s", self.db_path)

    async def close(self) -> None:
        """Close the database connection."""
        if self._conn:
            await self._conn.close()
            self._conn = None

    async def __aenter__(self) -> ConfigStore:
        await self.connect()
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.close()

    def _require_conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("ConfigStore not connected. Call connect() first.")
        return self._conn

    async def load_config(self) -> AppConfig:
        """Load the full application configuration."""
        conn = self._require_conn()
        async with conn.execute("SELECT data FROM app_config WHERE id = 1") as cursor:
            row = await cursor.fetchone()
        if row is None:
            return AppConfig()
        data = json.loads(row[0])
        return AppConfig.model_validate(data)

    async def save_config(self, config: AppConfig) -> None:
        """Save the full application configuration."""
        conn = self._require_conn()
        data = config.model_dump_json(indent=2)
        try:
            await conn.execute(
                """
                INSERT INTO app_config (id, data, updated_at)
                VALUES (1, ?, datetime('now'))
                ON CONFLICT(id) DO UPDATE SET data = excluded.data,
                                               updated_at = excluded.updated_at
                """,
                (data,),
            )
            await conn.execute("DELETE FROM reward_mappings")
            for reward in config.rewards:
                await conn.execute(
                    """
                    INSERT INTO reward_mappings (reward_id, reward_name, enabled, data, updated_at)
                    VALUES (?, ?, ?, ?, datetime('now'))
                    """,
                    (
                        reward.reward_id,
                        reward.reward_name,
                        1 if reward.enabled else 0,
                        reward.model_dump_json(),
                    ),
                )
            await conn.commit()
        except BaseException:
            with contextlib.suppress(Exception):
                await conn.rollback()
            raise
        logger.debug("Config saved")

    async def load_reward_mappings(self) -> list[dict]:
        """Load all reward mappings from the dedicated table."""
        conn = self._require_conn()
        results = []
        async with conn.execute(
            "SELECT data FROM reward_mappings ORDER BY reward_name"
        ) as cursor:
            async for row in cursor:
                results.append(json.loads(row[0]))
        return results

    async def get_setting(self, key: str, default: str = "") -> str:
        """Get a single setting value."""
        config = await self.load_config()
        return getattr(config, key, default)  # type: ignore[return-value]

    async def delete_reward_mapping(self, reward_id: str) -> None:
        """Delete a reward mapping from both configuration representations."""
        config = await self.load_config()
        config.rewards = [r for r in config.rewards if r.reward_id != reward_id]
        await self.save_config(config)
