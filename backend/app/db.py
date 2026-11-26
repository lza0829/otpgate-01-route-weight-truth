from __future__ import annotations
import sqlite3
from contextlib import contextmanager
from app.config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS channels (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  code TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  role TEXT NOT NULL CHECK(role IN ('主路','备路')),
  weight INTEGER NOT NULL DEFAULT 100,
  status TEXT NOT NULL DEFAULT '启用' CHECK(status IN ('启用','熔断中','停用')),
  concurrency_limit INTEGER NOT NULL DEFAULT 20,
  fail_threshold INTEGER NOT NULL DEFAULT 3,
  consecutive_fails INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS route_policy (
  id INTEGER PRIMARY KEY CHECK(id = 1),
  mode TEXT NOT NULL DEFAULT '权重' CHECK(mode IN ('权重','强制主路','强制备路')),
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sends (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  serial TEXT NOT NULL UNIQUE,
  phone_mask TEXT NOT NULL,
  scene TEXT NOT NULL DEFAULT '登录',
  status TEXT NOT NULL DEFAULT '待投递'
    CHECK(status IN ('待投递','投递中','已送达','已失败','已切备')),
  channel_id INTEGER,
  failover_channel_id INTEGER,
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  sent_at TEXT,
  finished_at TEXT,
  -- 择路真源（臂 A）：投递当下把权重/策略快照与命中通道物化到本行。
  channel_materialized INTEGER NOT NULL DEFAULT 0,
  materialized_at TEXT,
  pick_mode TEXT NOT NULL DEFAULT '',
  weight_main INTEGER,
  weight_backup INTEGER,
  pick_weight INTEGER,
  FOREIGN KEY(channel_id) REFERENCES channels(id),
  FOREIGN KEY(failover_channel_id) REFERENCES channels(id)
);
CREATE TABLE IF NOT EXISTS receipts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  send_id INTEGER NOT NULL,
  channel_id INTEGER NOT NULL,
  result TEXT NOT NULL CHECK(result IN ('成功','失败')),
  vendor_code TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  FOREIGN KEY(send_id) REFERENCES sends(id),
  FOREIGN KEY(channel_id) REFERENCES channels(id)
);
CREATE TABLE IF NOT EXISTS break_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  channel_id INTEGER NOT NULL,
  action TEXT NOT NULL CHECK(action IN ('熔断','恢复','切备')),
  send_id INTEGER,
  created_at TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  FOREIGN KEY(channel_id) REFERENCES channels(id),
  FOREIGN KEY(send_id) REFERENCES sends(id)
);
CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,
  ref_id INTEGER,
  action TEXT NOT NULL,
  created_at TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT ''
);
-- 投递轨迹里的选路痕迹。臂 A 下仅为“附件/旁证”，不得反过来覆盖 sends 物化通道。
CREATE TABLE IF NOT EXISTS route_traces (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  send_id INTEGER NOT NULL,
  seq INTEGER NOT NULL DEFAULT 0,
  stage TEXT NOT NULL,
  policy_mode TEXT NOT NULL DEFAULT '',
  truth_arm TEXT NOT NULL DEFAULT 'materialized',
  weight_main INTEGER,
  weight_backup INTEGER,
  decisive_weight INTEGER,
  candidates_json TEXT NOT NULL DEFAULT '[]',
  channel_id INTEGER,
  channel_name TEXT NOT NULL DEFAULT '',
  role TEXT NOT NULL DEFAULT '',
  forced INTEGER NOT NULL DEFAULT 0,
  authoritative INTEGER NOT NULL DEFAULT 0,
  reason TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  FOREIGN KEY(send_id) REFERENCES sends(id),
  FOREIGN KEY(channel_id) REFERENCES channels(id)
);
-- 路况在途桶：由 sends 物化通道按“实际投递通道”集合重算的可重建缓存。
CREATE TABLE IF NOT EXISTS road_buckets (
  channel_id INTEGER PRIMARY KEY,
  inflight INTEGER NOT NULL DEFAULT 0,
  twisted INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL,
  FOREIGN KEY(channel_id) REFERENCES channels(id)
);
-- 轧差重放快照：上次按物化真源重放后落下的缓存，可拧花、可纠偏。
CREATE TABLE IF NOT EXISTS reconcile_snapshot (
  id INTEGER PRIMARY KEY CHECK(id = 1),
  caliber_json TEXT NOT NULL DEFAULT '{}',
  twisted INTEGER NOT NULL DEFAULT 0,
  updated_at TEXT NOT NULL
);
"""

# 旧库增量列（CREATE TABLE IF NOT EXISTS 不会给已存在的 sends 补列）。
_SEND_COLUMNS = {
    "channel_materialized": "INTEGER NOT NULL DEFAULT 0",
    "materialized_at": "TEXT",
    "pick_mode": "TEXT NOT NULL DEFAULT ''",
    "weight_main": "INTEGER",
    "weight_backup": "INTEGER",
    "pick_weight": "INTEGER",
}


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


@contextmanager
def db():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _migrate(conn: sqlite3.Connection) -> None:
    existing = {r["name"] for r in conn.execute("PRAGMA table_info(sends)").fetchall()}
    for name, decl in _SEND_COLUMNS.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE sends ADD COLUMN {name} {decl}")


def init_db() -> None:
    with db() as conn:
        conn.executescript(SCHEMA)
        _migrate(conn)


def row_to_dict(row: sqlite3.Row | None) -> dict | None:
    return dict(row) if row is not None else None


def rows_to_list(rows) -> list[dict]:
    return [dict(r) for r in rows]
