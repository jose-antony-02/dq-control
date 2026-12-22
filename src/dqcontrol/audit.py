"""Append-only audit trail in SQLite: every run, every rule, every outcome."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .engine import Result

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id INTEGER PRIMARY KEY AUTOINCREMENT, started_utc TEXT NOT NULL,
  rules_file TEXT NOT NULL, data_folder TEXT NOT NULL, blocking_failure INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS results (
  run_id INTEGER NOT NULL REFERENCES runs(run_id), rule_id TEXT NOT NULL,
  table_name TEXT NOT NULL, column_name TEXT NOT NULL, check_name TEXT NOT NULL,
  severity TEXT NOT NULL, total_rows INTEGER NOT NULL, failed_rows INTEGER NOT NULL,
  status TEXT NOT NULL, sample TEXT);
"""


def record(db: Path, results: list[Result], rules_file: str, data_folder: str, blocking: bool) -> int:
    con = sqlite3.connect(db)
    try:
        con.executescript(SCHEMA)
        cur = con.execute("INSERT INTO runs(started_utc, rules_file, data_folder, blocking_failure) "
                          "VALUES (?,?,?,?)", (datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                              rules_file, data_folder, int(blocking)))
        run_id = cur.lastrowid
        con.executemany(
            "INSERT INTO results VALUES (?,?,?,?,?,?,?,?,?,?)",
            [(run_id, x.rule_id, x.table, x.column, x.check, x.severity, x.total, x.failed,
              x.status, " | ".join(x.sample)) for x in results])
        con.commit()
        return run_id
    finally:
        con.close()


def history(db: Path, limit: int = 10) -> list[tuple]:
    con = sqlite3.connect(db)
    try:
        con.executescript(SCHEMA)
        return con.execute(
            "SELECT r.run_id, r.started_utc, r.blocking_failure, "
            "SUM(s.status='fail'), COUNT(*) FROM runs r JOIN results s USING(run_id) "
            "GROUP BY r.run_id ORDER BY r.run_id DESC LIMIT ?", (limit,)).fetchall()
    finally:
        con.close()
