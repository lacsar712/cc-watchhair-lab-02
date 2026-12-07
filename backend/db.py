# -*- coding: utf-8 -*-
from __future__ import annotations
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(os.environ.get("WATCHHAIR_DATA") or "/data")
DB_PATH = DATA / "watchhair.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS movement_in(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  move_no TEXT NOT NULL,
  caliber TEXT NOT NULL,
  qty REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS hairspring_pick(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hair_no TEXT NOT NULL,
  move_no TEXT NOT NULL,
  spring_code TEXT NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS balance_fit(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  bal_no TEXT NOT NULL,
  hair_no TEXT NOT NULL,
  amp_deg REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS isochron_test(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  iso_no TEXT NOT NULL,
  bal_no TEXT NOT NULL,
  delta_s REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS position_test(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  pos_no TEXT NOT NULL,
  bal_no TEXT NOT NULL,
  pos_delta REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS temp_comp(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  temp_no TEXT NOT NULL,
  bal_no TEXT NOT NULL,
  comp_ppm REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS rate_run(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  rate_no TEXT NOT NULL,
  bal_no TEXT NOT NULL,
  spd_s REAL NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS final_cert(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cert_no TEXT NOT NULL,
  rate_no TEXT NOT NULL,
  seal_code TEXT NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  password TEXT NOT NULL,
  role TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  table_name TEXT, row_id INTEGER, action TEXT, detail TEXT, actor TEXT, created_at TEXT
);
-- watchhair-02 伯尔尼动平衡台：三片校正片明细（与装校主记录捆死的账内明细）
CREATE TABLE IF NOT EXISTS correction_piece(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  group_code TEXT NOT NULL,          -- 装校组码 = balance_fit.bal_no
  fit_id INTEGER,                    -- 升正/落号后的正式装校主记录 id
  voucher_id INTEGER,                -- 来自哪张独立凭证（乙案跨表双写挂钩）
  slot_no INTEGER NOT NULL,          -- 片位 1/2/3（伯尔尼台规定三片齐）
  piece_code TEXT NOT NULL,          -- 校正片码
  spec TEXT,
  weight_mg REAL,
  status TEXT NOT NULL DEFAULT '在片',
  actor TEXT,
  created_at TEXT,
  updated_at TEXT,
  UNIQUE(group_code, slot_no)
);
-- 乙案：落号意图先沉的独立凭证（正式 balance_fit 升正前不落主表）
CREATE TABLE IF NOT EXISTS balance_voucher(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  voucher_no TEXT NOT NULL UNIQUE,
  group_code TEXT NOT NULL,
  bal_no TEXT NOT NULL,
  hair_no TEXT NOT NULL,
  amp_deg REAL NOT NULL DEFAULT 0,
  intent TEXT,                       -- 原始落号意图 JSON（审计留存）
  status TEXT NOT NULL,              -- 凭证待齐 / 凭证齐套 / 已升正
  missing_codes TEXT NOT NULL DEFAULT '[]',  -- 缺片码 JSON 列表（全链路同码）
  piece_count INTEGER NOT NULL DEFAULT 0,
  actor TEXT,
  audit_id INTEGER,
  promoted_fit_id INTEGER,
  note TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS balance_voucher_piece(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  voucher_id INTEGER NOT NULL,
  slot_no INTEGER NOT NULL,
  piece_code TEXT NOT NULL,
  spec TEXT,
  weight_mg REAL,
  status TEXT NOT NULL DEFAULT '凭证片',
  created_at TEXT,
  UNIQUE(voucher_id, slot_no)
);
-- 同一装校组同一片位只能有一片；同一游丝点只允许一路正式落号（争用门闩，部分唯一索引）
CREATE UNIQUE INDEX IF NOT EXISTS ux_correction_piece_group_slot
  ON correction_piece(group_code, slot_no);
CREATE UNIQUE INDEX IF NOT EXISTS ux_balance_fit_hair_formal
  ON balance_fit(hair_no) WHERE status='正式';
CREATE INDEX IF NOT EXISTS ix_correction_piece_fit ON correction_piece(fit_id);
CREATE INDEX IF NOT EXISTS ix_correction_piece_voucher ON correction_piece(voucher_id);
CREATE INDEX IF NOT EXISTS ix_balance_voucher_group ON balance_voucher(group_code);
CREATE INDEX IF NOT EXISTS ix_balance_voucher_piece_voucher ON balance_voucher_piece(voucher_id);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def connect(timeout: float = 15.0) -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=timeout)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=15000")
    return conn


def ensure_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)
        conn.commit()


def audit(table: str, row_id: int, action: str, detail: str, actor: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at) VALUES (?,?,?,?,?,?)",
            (table, row_id, action, detail, actor, now_iso()),
        )
        conn.commit()
