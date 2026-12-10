"""SQLite 场外信息表。"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

from app.intel.cleaner import CHINA_TZ, extract_stock_code

ROOT = Path(__file__).resolve().parents[2]
DB_PATH = ROOT / "data" / "stock_intel.sqlite"

SCHEMA = """
CREATE TABLE IF NOT EXISTS stock_intel (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,
  stock_code    TEXT NOT NULL,
  source        TEXT NOT NULL,
  title         TEXT NOT NULL,
  raw_content   TEXT NOT NULL,
  clean_content TEXT NOT NULL,
  url           TEXT NOT NULL,
  content_hash  TEXT NOT NULL UNIQUE,
  published_at  TEXT NOT NULL,
  fetched_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_intel_query
  ON stock_intel (stock_code, published_at DESC);
CREATE TABLE IF NOT EXISTS stock_intel_queries (
  query TEXT NOT NULL COLLATE NOCASE,
  content_hash TEXT NOT NULL REFERENCES stock_intel(content_hash) ON DELETE CASCADE,
  PRIMARY KEY (query, content_hash)
);
CREATE TABLE IF NOT EXISTS stock_intel_references (
  id            INTEGER PRIMARY KEY,
  content_hash  TEXT NOT NULL REFERENCES stock_intel(content_hash) ON DELETE CASCADE,
  source        TEXT NOT NULL,
  url           TEXT NOT NULL,
  raw_content   TEXT NOT NULL,
  clean_content TEXT NOT NULL,
  published_at  TEXT NOT NULL,
  fetched_at    TEXT NOT NULL,
  UNIQUE (content_hash, source, url)
);
"""


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


@contextmanager
def session():
    conn = _connect()
    try:
        conn.executescript(SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def insert_many(rows: Iterable[dict[str, Any]], query: str = "") -> tuple[int, int, int]:
    inserted = 0
    skipped = 0
    references_added = 0
    now = datetime.now(CHINA_TZ).strftime("%Y-%m-%d %H:%M:%S")
    with session() as conn:
        for row in rows:
            payload = {
                "stock_code": row["stock_code"],
                "source": row["source"],
                "title": row["title"],
                "raw_content": row["raw_content"],
                "clean_content": row["clean_content"],
                "url": row["url"],
                "content_hash": row["content_hash"],
                "published_at": row["published_at"],
                "fetched_at": now,
            }
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO stock_intel (
                  stock_code, source, title, raw_content, clean_content,
                  url, content_hash, published_at, fetched_at
                ) VALUES (
                  :stock_code, :source, :title, :raw_content, :clean_content,
                  :url, :content_hash, :published_at, :fetched_at
                )
                """,
                payload,
            )
            if query and query != row["stock_code"]:
                conn.execute(
                    "INSERT OR IGNORE INTO stock_intel_queries (query, content_hash) VALUES (?, ?)",
                    (query, row["content_hash"]),
                )
            if cursor.rowcount:
                inserted += 1
            else:
                skipped += 1
                reference = conn.execute(
                    """
                    INSERT OR IGNORE INTO stock_intel_references (
                      content_hash, source, url, raw_content, clean_content, published_at, fetched_at
                    )
                    SELECT :content_hash, :source, :url, :raw_content, :clean_content, :published_at, :fetched_at
                    FROM stock_intel
                    WHERE content_hash = :content_hash AND (source != :source OR url != :url)
                    """,
                    payload,
                )
                references_added += reference.rowcount
    return inserted, skipped, references_added


def list_items(query: str, stock_code: str | None = None) -> list[dict[str, Any]]:
    with session() as conn:
        sql = """
            SELECT id, stock_code, source, title, raw_content, clean_content,
                   url, published_at, fetched_at, content_hash
            FROM stock_intel
            WHERE (stock_code IN (?, ?) OR content_hash IN (
                SELECT content_hash FROM stock_intel_queries WHERE query = ?
            )
        """
        params: list[Any] = [query, stock_code or query, query]
        if not extract_stock_code(query):
            sql += " OR instr(lower(title), lower(?)) > 0"
            params.append(query)
        sql += ")"
        sql = f"""
            WITH matching_articles AS ({sql}),
            publications AS (
                SELECT * FROM matching_articles
                UNION ALL
                SELECT -ref.id, article.stock_code, ref.source, article.title,
                       ref.raw_content, ref.clean_content, ref.url,
                       ref.published_at, ref.fetched_at, ref.content_hash
                FROM matching_articles AS article
                JOIN stock_intel_references AS ref USING (content_hash)
            )
            SELECT * FROM publications
        """
        sql += " ORDER BY published_at DESC, id DESC"
        return [dict(row) for row in conn.execute(sql, params).fetchall()]
