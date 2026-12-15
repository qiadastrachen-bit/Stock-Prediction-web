"""真实行情缓存的 SQLite 持久层。

只缓存上游返回后的领域 JSON；不保存 API Key，也不把行情缓存提交到 Git。
"""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
import sqlite3

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CACHE_PATH = PROJECT_ROOT / "data" / "market_cache.sqlite"
TABLE = "market_cache"


@dataclass(frozen=True)
class CacheHit:
    payload: str
    fetched_at: float


class MarketCache:
    def __init__(self, path: Path | str = CACHE_PATH) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=5)) as connection:
            connection.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {TABLE} (
                    key TEXT PRIMARY KEY,
                    payload TEXT NOT NULL,
                    fetched_at REAL NOT NULL
                )
                """
            )
            connection.commit()

    def get(self, key: str) -> CacheHit | None:
        with closing(sqlite3.connect(self.path, timeout=5)) as connection:
            row = connection.execute(
                f"SELECT payload, fetched_at FROM {TABLE} WHERE key = ?", (key,)
            ).fetchone()
        if row is None:
            return None
        return CacheHit(payload=row[0], fetched_at=float(row[1]))

    def put(self, key: str, payload: str, fetched_at: float) -> None:
        with closing(sqlite3.connect(self.path, timeout=5)) as connection:
            connection.execute(
                f"""
                INSERT INTO {TABLE} (key, payload, fetched_at) VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    payload = excluded.payload,
                    fetched_at = excluded.fetched_at
                """,
                (key, payload, fetched_at),
            )
            connection.commit()
