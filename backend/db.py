# -*- coding: utf-8 -*-
from __future__ import annotations
import os
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(os.environ.get("WAXCOMB_DATA") or "/data")
DB_PATH = DATA / "waxcomb.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  password TEXT NOT NULL,
  role TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS hive_registry(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hive_no TEXT NOT NULL, yard TEXT NOT NULL, frames REAL NOT NULL,
  status TEXT NOT NULL, note TEXT, actor TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS harvest_shift(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  shift_no TEXT NOT NULL, hive_no TEXT NOT NULL, target_baum REAL NOT NULL,
  status TEXT NOT NULL, note TEXT, actor TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS comb_sample(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  sample_no TEXT NOT NULL, shift_no TEXT NOT NULL, cells_pct REAL NOT NULL,
  status TEXT NOT NULL, note TEXT, actor TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS extract_batch(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  extract_no TEXT NOT NULL, shift_no TEXT NOT NULL, kg REAL NOT NULL, gap_hours REAL NOT NULL,
  status TEXT NOT NULL, note TEXT, actor TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS moisture_refract(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  refract_no TEXT NOT NULL, shift_no TEXT NOT NULL, brix REAL NOT NULL,
  status TEXT NOT NULL, note TEXT, actor TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS adulteration_screen(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  screen_no TEXT NOT NULL, shift_no TEXT NOT NULL, flag TEXT NOT NULL,
  status TEXT NOT NULL, note TEXT, actor TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS fill_batch(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  fill_no TEXT NOT NULL, shift_no TEXT NOT NULL, liters REAL NOT NULL,
  status TEXT NOT NULL, note TEXT, actor TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS triad_ready_ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  shift_no TEXT NOT NULL,
  comb_ready INTEGER NOT NULL DEFAULT 0,
  moisture_ready INTEGER NOT NULL DEFAULT 0,
  adulteration_ready INTEGER NOT NULL DEFAULT 0,
  fingerprint TEXT,
  actor TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS label_seal(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  label_no TEXT NOT NULL, fill_no TEXT NOT NULL, batch_code TEXT NOT NULL,
  status TEXT NOT NULL, note TEXT, actor TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  table_name TEXT, row_id INTEGER, action TEXT, detail TEXT, actor TEXT, created_at TEXT
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def ensure_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        # 幂等唯一索引：新库旧库都补齐立灌单轨硬约束（同号唯一、同班唯一）
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_fill_no ON fill_batch(fill_no)")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_fill_shift ON fill_batch(shift_no)")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_triad_shift ON triad_ready_ledger(shift_no)")
        conn.commit()


def audit(table: str, row_id: int, action: str, detail: str, actor: str) -> None:
    # 并发立灌时审计写入可能撞他方持有的写锁，退避重试，避免赢家在审计环节被误伤
    deadline = time.monotonic() + 5.0
    while True:
        try:
            with connect() as conn:
                conn.execute(
                    "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at) VALUES (?,?,?,?,?,?)",
                    (table, row_id, action, detail, actor, now_iso()),
                )
                conn.commit()
            return
        except sqlite3.OperationalError as exc:
            if "locked" in str(exc) and time.monotonic() < deadline:
                time.sleep(0.05)
                continue
            raise
