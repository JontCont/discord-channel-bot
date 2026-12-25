"""
RSS Feed Repository (Data Access Layer).

負責 rss_feed_rules 與 rss_posted_items SQLite 資料表之 CRUD 與去重持久化。
相依層級：僅依賴 aiosqlite 與領域模型 RssFeedRule，不包含業務驗證與 Discord 邏輯。
"""
from pathlib import Path
from typing import Any, Mapping

import aiosqlite

from models.rss_feed import RssFeedRule


_ALLOWED_UPDATE_COLUMNS = frozenset(
    {
        "name",
        "feed_url",
        "channel_id",
        "enabled",
        "schedule_type",
        "schedule_time",
        "interval_minutes",
        "max_items",
        "embed_title",
        "embed_color",
        "embed_layout",
        "embed_image_mode",
        "embed_summary_length",
        "embed_show_footer",
        "updated_at",
    }
)

_MIGRATION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("embed_layout", "TEXT NOT NULL DEFAULT 'cards'"),
    ("embed_image_mode", "TEXT NOT NULL DEFAULT 'thumbnail'"),
    ("embed_summary_length", "INTEGER NOT NULL DEFAULT 150"),
    ("embed_show_footer", "INTEGER NOT NULL DEFAULT 1"),
)


class RssFeedDB:
    """Async SQLite storage for per-guild RSS feed rules and dedup history."""

    def __init__(self, db_path: str = "data/rss_feeds.db"):
        self.db_path = db_path
        self._db: aiosqlite.Connection | None = None

    async def init(self) -> None:
        """Create DB directory, connect, enable foreign keys, and ensure tables exist."""
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self.db_path)
        self._db.row_factory = aiosqlite.Row
        await self._db.execute("PRAGMA foreign_keys = ON")
        await self._db.executescript(
            """
            CREATE TABLE IF NOT EXISTS rss_feed_rules (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                guild_id         INTEGER NOT NULL,
                name             TEXT NOT NULL,
                feed_url         TEXT NOT NULL,
                channel_id       TEXT NOT NULL,
                enabled          INTEGER NOT NULL DEFAULT 1,
                schedule_type    TEXT NOT NULL DEFAULT 'daily',
                schedule_time    TEXT NOT NULL DEFAULT '08:00',
                interval_minutes INTEGER NOT NULL DEFAULT 60,
                max_items        INTEGER NOT NULL DEFAULT 5,
                embed_title      TEXT NOT NULL DEFAULT '',
                embed_color      TEXT NOT NULL DEFAULT '#5865F2',
                embed_layout     TEXT NOT NULL DEFAULT 'cards',
                embed_image_mode TEXT NOT NULL DEFAULT 'thumbnail',
                embed_summary_length INTEGER NOT NULL DEFAULT 150,
                embed_show_footer INTEGER NOT NULL DEFAULT 1,
                last_checked_at  TEXT DEFAULT NULL,
                last_posted_at   TEXT DEFAULT NULL,
                created_at       TEXT NOT NULL,
                updated_at       TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_rss_feed_rules_guild
                ON rss_feed_rules (guild_id);

            CREATE TABLE IF NOT EXISTS rss_posted_items (
                rule_id   INTEGER NOT NULL,
                item_link TEXT NOT NULL,
                posted_at TEXT NOT NULL,
                PRIMARY KEY (rule_id, item_link),
                FOREIGN KEY (rule_id) REFERENCES rss_feed_rules(id) ON DELETE CASCADE
            );
            """
        )
        async with self._db.execute("PRAGMA table_info(rss_feed_rules)") as cur:
            columns = {str(row["name"]) for row in await cur.fetchall()}
        for col_name, col_def in _MIGRATION_COLUMNS:
            if col_name not in columns:
                await self._db.execute(
                    f"ALTER TABLE rss_feed_rules ADD COLUMN {col_name} {col_def}"
                )
        await self._db.commit()

    async def close(self) -> None:
        """Close the database connection."""
        if self._db is not None:
            await self._db.close()
            self._db = None

    def _ensure_initialized(self) -> aiosqlite.Connection:
        if self._db is None:
            raise RuntimeError("RssFeedDB.init() must be called first")
        return self._db

    @staticmethod
    def _row_to_rule(row: aiosqlite.Row) -> RssFeedRule:
        return RssFeedRule(
            id=int(row["id"]),
            guild_id=int(row["guild_id"]),
            name=str(row["name"]),
            feed_url=str(row["feed_url"]),
            channel_id=str(row["channel_id"]),
            enabled=bool(row["enabled"]),
            schedule_type=str(row["schedule_type"]),
            schedule_time=str(row["schedule_time"]),
            interval_minutes=int(row["interval_minutes"]),
            max_items=int(row["max_items"]),
            embed_title=str(row["embed_title"]),
            embed_color=str(row["embed_color"]),
            embed_layout=str(row["embed_layout"]),
            embed_image_mode=str(row["embed_image_mode"]),
            embed_summary_length=int(row["embed_summary_length"]),
            embed_show_footer=bool(row["embed_show_footer"]),
            last_checked_at=row["last_checked_at"],
            last_posted_at=row["last_posted_at"],
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
        )

    async def list_rules(self, guild_id: int) -> list[RssFeedRule]:
        """List all RSS feed rules configured for a guild."""
        db = self._ensure_initialized()
        async with db.execute(
            "SELECT * FROM rss_feed_rules WHERE guild_id = ? ORDER BY id ASC",
            (guild_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [self._row_to_rule(row) for row in rows]

    async def list_enabled_rules(self) -> list[RssFeedRule]:
        """List all enabled RSS feed rules across all guilds."""
        db = self._ensure_initialized()
        async with db.execute(
            "SELECT * FROM rss_feed_rules WHERE enabled = 1 ORDER BY id ASC"
        ) as cur:
            rows = await cur.fetchall()
        return [self._row_to_rule(row) for row in rows]

    async def get_rule(self, guild_id: int, rule_id: int) -> RssFeedRule | None:
        """Fetch a single rule owned by the given guild."""
        db = self._ensure_initialized()
        async with db.execute(
            "SELECT * FROM rss_feed_rules WHERE id = ? AND guild_id = ?",
            (rule_id, guild_id),
        ) as cur:
            row = await cur.fetchone()
        return self._row_to_rule(row) if row is not None else None

    async def create_rule(
        self,
        *,
        guild_id: int,
        name: str,
        feed_url: str,
        channel_id: str,
        enabled: bool,
        schedule_type: str,
        schedule_time: str,
        interval_minutes: int,
        max_items: int,
        embed_title: str,
        embed_color: str,
        embed_layout: str = "cards",
        embed_image_mode: str = "thumbnail",
        embed_summary_length: int = 150,
        embed_show_footer: bool = True,
        created_at: str,
    ) -> RssFeedRule:
        """Insert a new RSS feed rule and return the persisted entity."""
        db = self._ensure_initialized()
        async with db.execute(
            """
            INSERT INTO rss_feed_rules (
                guild_id, name, feed_url, channel_id, enabled,
                schedule_type, schedule_time, interval_minutes,
                max_items, embed_title, embed_color,
                embed_layout, embed_image_mode, embed_summary_length, embed_show_footer,
                created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                guild_id,
                name,
                feed_url,
                channel_id,
                int(enabled),
                schedule_type,
                schedule_time,
                interval_minutes,
                max_items,
                embed_title,
                embed_color,
                embed_layout,
                embed_image_mode,
                embed_summary_length,
                int(embed_show_footer),
                created_at,
                created_at,
            ),
        ) as cur:
            rule_id = cur.lastrowid
        await db.commit()
        created = await self.get_rule(guild_id, int(rule_id))
        if created is None:
            raise RuntimeError("Failed to reload newly created RSS feed rule")
        return created

    async def update_rule(
        self,
        guild_id: int,
        rule_id: int,
        fields: Mapping[str, Any],
    ) -> RssFeedRule | None:
        """Update whitelisted columns of an existing rule and return it."""
        db = self._ensure_initialized()
        safe_fields = {
            key: (int(value) if key in {"enabled", "embed_show_footer"} else value)
            for key, value in fields.items()
            if key in _ALLOWED_UPDATE_COLUMNS
        }
        if not safe_fields:
            return await self.get_rule(guild_id, rule_id)

        assignments = ", ".join(f"{col} = ?" for col in safe_fields)
        params = [*safe_fields.values(), rule_id, guild_id]
        async with db.execute(
            f"UPDATE rss_feed_rules SET {assignments} WHERE id = ? AND guild_id = ?",
            params,
        ) as cur:
            changed = cur.rowcount
        await db.commit()
        if changed == 0:
            return None
        return await self.get_rule(guild_id, rule_id)

    async def delete_rule(self, guild_id: int, rule_id: int) -> bool:
        """Delete a rule (and cascade delete posted items). Returns True if deleted."""
        db = self._ensure_initialized()
        async with db.execute(
            "DELETE FROM rss_feed_rules WHERE id = ? AND guild_id = ?",
            (rule_id, guild_id),
        ) as cur:
            deleted = cur.rowcount > 0
        await db.commit()
        return deleted

    async def posted_links(self, rule_id: int) -> set[str]:
        """Return all item links already posted for a rule."""
        db = self._ensure_initialized()
        async with db.execute(
            "SELECT item_link FROM rss_posted_items WHERE rule_id = ?",
            (rule_id,),
        ) as cur:
            rows = await cur.fetchall()
        return {str(row["item_link"]) for row in rows}

    async def mark_posted(
        self, rule_id: int, links: list[str], posted_at: str
    ) -> None:
        """Persist posted links for dedup."""
        if not links:
            return
        db = self._ensure_initialized()
        await db.executemany(
            """
            INSERT OR IGNORE INTO rss_posted_items (rule_id, item_link, posted_at)
            VALUES (?, ?, ?)
            """,
            [(rule_id, link, posted_at) for link in links],
        )
        await db.commit()

    async def update_timestamps(
        self,
        rule_id: int,
        *,
        last_checked_at: str,
        last_posted_at: str | None = None,
    ) -> None:
        """Update execution timestamps after a check/post run."""
        db = self._ensure_initialized()
        if last_posted_at is not None:
            await db.execute(
                """
                UPDATE rss_feed_rules
                SET last_checked_at = ?, last_posted_at = ?
                WHERE id = ?
                """,
                (last_checked_at, last_posted_at, rule_id),
            )
        else:
            await db.execute(
                "UPDATE rss_feed_rules SET last_checked_at = ? WHERE id = ?",
                (last_checked_at, rule_id),
            )
        await db.commit()
