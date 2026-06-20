import sqlite3
import os
from contextlib import contextmanager
from datetime import datetime
from src.paths import DB_PATH


@contextmanager
def _db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with _db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS applied_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_id TEXT NOT NULL,
                job_title TEXT,
                company TEXT,
                job_url TEXT,
                applied_at TEXT,
                status TEXT DEFAULT 'applied',
                fail_reason TEXT
            )
        """)
        columns = [r[1] for r in conn.execute("PRAGMA table_info(applied_jobs)").fetchall()]
        if "fail_reason" not in columns:
            conn.execute("ALTER TABLE applied_jobs ADD COLUMN fail_reason TEXT")


def already_applied(job_id: str) -> bool:
    """Returns True only if the job was successfully applied — failures are retried."""
    with _db() as conn:
        row = conn.execute(
            "SELECT 1 FROM applied_jobs WHERE job_id = ? AND status = 'applied'",
            (job_id,),
        ).fetchone()
    return row is not None


def mark_applied(job_id: str, job_title: str, company: str, job_url: str):
    with _db() as conn:
        conn.execute("DELETE FROM applied_jobs WHERE job_id = ? AND status = 'failed'", (job_id,))
        conn.execute(
            "INSERT INTO applied_jobs (job_id, job_title, company, job_url, applied_at, status) VALUES (?, ?, ?, ?, ?, 'applied')",
            (job_id, job_title, company, job_url, datetime.now().isoformat()),
        )


def mark_failed(job_id: str, job_title: str, company: str, job_url: str, reason: str = ""):
    with _db() as conn:
        existing = conn.execute("SELECT status FROM applied_jobs WHERE job_id = ?", (job_id,)).fetchone()
        if existing and existing[0] == "applied":
            return
        conn.execute(
            "INSERT OR REPLACE INTO applied_jobs (job_id, job_title, company, job_url, applied_at, status, fail_reason) VALUES (?, ?, ?, ?, ?, 'failed', ?)",
            (job_id, job_title, company, job_url, datetime.now().isoformat(), reason),
        )


def get_daily_count() -> int:
    today = datetime.now().strftime("%Y-%m-%d")
    with _db() as conn:
        row = conn.execute(
            "SELECT COUNT(*) FROM applied_jobs WHERE applied_at LIKE ? AND status = 'applied'",
            (f"{today}%",),
        ).fetchone()
    return row[0] if row else 0


def get_failed_jobs() -> list:
    with _db() as conn:
        rows = conn.execute(
            "SELECT job_title, company, job_url, applied_at, fail_reason FROM applied_jobs WHERE status = 'failed' ORDER BY applied_at DESC"
        ).fetchall()
    return [
        {"title": r[0], "company": r[1], "url": r[2], "failed_at": r[3], "reason": r[4]}
        for r in rows
    ]
