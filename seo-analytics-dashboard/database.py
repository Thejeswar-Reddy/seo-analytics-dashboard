"""database.py - SQLite storage for imported search performance data.

Tables
  datasets(id, name UNIQUE, source 'sample'|'gsc', imported_at)
  search_performance(dataset_id, date, query, page, clicks, impressions, position)
    UNIQUE(dataset_id, date, query, page)  -> importing the same file again cannot create duplicates.
"""
import os
import sqlite3
from datetime import datetime
from pathlib import Path

import pandas as pd

DEFAULT_DB = Path(__file__).parent / "data" / "seo_analytics.db"
SAMPLE_DATASET_NAME = "SAMPLE DATA (fictional demo)"

SCHEMA = """
CREATE TABLE IF NOT EXISTS datasets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    source TEXT NOT NULL CHECK (source IN ('sample', 'gsc')),
    imported_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS search_performance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dataset_id INTEGER NOT NULL REFERENCES datasets(id) ON DELETE CASCADE,
    date TEXT NOT NULL,
    query TEXT NOT NULL,
    page TEXT NOT NULL,
    clicks INTEGER NOT NULL,
    impressions INTEGER NOT NULL,
    position REAL,
    UNIQUE (dataset_id, date, query, page)
);
CREATE INDEX IF NOT EXISTS idx_sp_dataset_date ON search_performance(dataset_id, date);
CREATE INDEX IF NOT EXISTS idx_sp_page ON search_performance(dataset_id, page);
"""


def connect(path=None):
    """Open the database (path argument > SEO_DB_PATH env variable > default) and make sure tables exist."""
    path = str(path or os.environ.get("SEO_DB_PATH") or DEFAULT_DB)
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def create_dataset(conn, name, source):
    """Return the id of dataset `name`, creating it if needed. A name cannot switch between sample and real."""
    name = (name or "").strip()
    if not name:
        raise ValueError("Dataset name cannot be empty.")
    row = conn.execute("SELECT id, source FROM datasets WHERE name = ?", (name,)).fetchone()
    if row:
        if row[1] != source:
            raise ValueError(f"The name '{name}' is already used by a {'sample' if row[1] == 'sample' else 'real'} dataset. Choose another name.")
        return row[0]
    cur = conn.execute("INSERT INTO datasets (name, source, imported_at) VALUES (?, ?, ?)",
                       (name, source, datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
    conn.commit()
    return cur.lastrowid


def insert_rows(conn, dataset_id, df):
    """Insert cleaned rows. Existing (date, query, page) rows are updated instead of duplicated.
    Returns (inserted, updated)."""
    before = conn.execute("SELECT COUNT(*) FROM search_performance WHERE dataset_id = ?", (dataset_id,)).fetchone()[0]
    rows = [(dataset_id, r.date, r.query, r.page, int(r.clicks), int(r.impressions),
             None if pd.isna(r.position) else float(r.position)) for r in df.itertuples(index=False)]
    conn.executemany(
        """INSERT INTO search_performance (dataset_id, date, query, page, clicks, impressions, position)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(dataset_id, date, query, page) DO UPDATE SET
               clicks = excluded.clicks, impressions = excluded.impressions, position = excluded.position""", rows)
    conn.commit()
    after = conn.execute("SELECT COUNT(*) FROM search_performance WHERE dataset_id = ?", (dataset_id,)).fetchone()[0]
    return after - before, len(rows) - (after - before)


def list_datasets(conn):
    """All datasets with row counts and date range, newest first."""
    return pd.read_sql_query(
        """SELECT d.id, d.name, d.source, d.imported_at, COUNT(s.id) AS row_count,
                  MIN(s.date) AS first_date, MAX(s.date) AS last_date
           FROM datasets d LEFT JOIN search_performance s ON s.dataset_id = d.id
           GROUP BY d.id ORDER BY d.id DESC""", conn)


def delete_dataset(conn, dataset_id):
    conn.execute("DELETE FROM search_performance WHERE dataset_id = ?", (dataset_id,))
    conn.execute("DELETE FROM datasets WHERE id = ?", (dataset_id,))
    conn.commit()


def get_rows(conn, dataset_id):
    """Retrieve every stored row of a dataset."""
    return pd.read_sql_query(
        "SELECT date, query, page, clicks, impressions, position FROM search_performance "
        "WHERE dataset_id = ? ORDER BY date, query, page", conn, params=(dataset_id,))


def list_pages(conn, dataset_id):
    rows = conn.execute("SELECT DISTINCT page FROM search_performance WHERE dataset_id = ? ORDER BY page", (dataset_id,))
    return [r[0] for r in rows]
