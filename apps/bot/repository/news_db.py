import aiosqlite
from pathlib import Path


class NewsDB:
    """Async SQLite helper recording already-posted news links (dedup)."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        self._db: aiosqlite.Connection | None = None

    async def init(self):
        """Create DB directory, connect, and ensure tables exist."""
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(self.db_path)
        await self._db.execute("""
            CREATE TABLE IF NOT EXISTS posted_news (
                link      TEXT PRIMARY KEY,
                posted_at TEXT NOT NULL DEFAULT (datetime('now'))
            )
        """)
        await self._db.commit()

    async def close(self):
        if self._db:
            await self._db.close()

    async def posted_links(self) -> set[str]:
        async with self._db.execute("SELECT link FROM posted_news") as cur:
            rows = await cur.fetchall()
        return {row[0] for row in rows}

    async def mark_posted(self, links: list[str]):
        await self._db.executemany(
            "INSERT OR IGNORE INTO posted_news (link) VALUES (?)",
            [(link,) for link in links],
        )
        await self._db.commit()
