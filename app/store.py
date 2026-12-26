"""Storage: conversations, messages, per-shipment timeline, opt-outs.

Postgres when DATABASE_URL is set (data survives restarts and redeploys), SQLite otherwise
(tests, local runs). Both use the same SQL; the few differences are translated in _sql().
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any, Optional

log = logging.getLogger("store")

SCHEMA = """
CREATE TABLE IF NOT EXISTS conversations (
  id TEXT PRIMARY KEY, awb TEXT, ndr_id TEXT, brand TEXT, reason_code TEXT,
  language TEXT, state TEXT, pending TEXT, outcome TEXT, customer_name TEXT,
  phone_hash TEXT, phone_masked TEXT, cod_amount REAL, item TEXT, tms_key TEXT, city TEXT,
  human_takeover INTEGER DEFAULT 0, created_at TEXT, updated_at TEXT,
  last_agent_at TEXT, last_customer_at TEXT, reminder_sent_at TEXT, resolved_at TEXT,
  llm_calls INTEGER DEFAULT 0, llm_cost_inr REAL DEFAULT 0, msgs_sent INTEGER DEFAULT 0,
  call_state TEXT, call_at TEXT, misses INTEGER DEFAULT 0, escalated_at TEXT, issue TEXT,
  lang_locked INTEGER DEFAULT 0, why_person TEXT, desk_note TEXT
);
CREATE INDEX IF NOT EXISTS conv_awb ON conversations(awb);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT, conv_id TEXT, ts TEXT, sender TEXT, text TEXT
);
CREATE INDEX IF NOT EXISTS msg_conv ON messages(conv_id);
CREATE TABLE IF NOT EXISTS timeline (
  id INTEGER PRIMARY KEY AUTOINCREMENT, awb TEXT, conv_id TEXT, ts TEXT, kind TEXT, detail TEXT
);
CREATE INDEX IF NOT EXISTS tl_awb ON timeline(awb);
CREATE TABLE IF NOT EXISTS optouts (phone_hash TEXT PRIMARY KEY, ts TEXT);
"""


NEW_COLUMNS = ("city TEXT", "call_state TEXT", "call_at TEXT", "misses INTEGER DEFAULT 0",
               "escalated_at TEXT", "issue TEXT", "lang_locked INTEGER DEFAULT 0",
               "why_person TEXT", "desk_note TEXT", "ai_summary TEXT",
               "source TEXT", "chat_seen_at TEXT", "channel TEXT", "wa_hash TEXT", "wa_to TEXT")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def hash_phone(phone: Optional[str]) -> str:
    return hashlib.sha256(("dlv:" + (phone or "")).encode()).hexdigest()[:24]


def mask_phone(phone: Optional[str]) -> str:
    p = phone or ""
    return ("XXXXXX" + p[-4:]) if len(p) >= 4 else "XXXX"


class _Result:
    """Same interface for SQLite and Postgres results: fetchone / fetchall / iteration."""

    def __init__(self, rows: list):
        self.rows = rows

    def fetchone(self):
        return self.rows[0] if self.rows else None

    def fetchall(self):
        return self.rows

    def __iter__(self):
        return iter(self.rows)


def clean_url(raw: str) -> str:
    """The postgres:// part of whatever was pasted: line breaks, quotes, "psql '...'" and all."""
    m = re.search(r"postgres(?:ql)?://[^\s'\"]+", raw or "")
    return m.group(0) if m else ""


def open_store(path: str) -> "Store":
    """Postgres when DATABASE_URL works; otherwise SQLite with a warning, so the site stays up."""
    try:
        return Store(path)
    except Exception as e:  # never log the error text: it can hold the host, user or password
        log.warning("DATABASE_URL is set but Postgres did not open (%s); using SQLite", type(e).__name__)
        return Store(path, url="")


class Store:
    def __init__(self, path: str = "ndr.db", url: Optional[str] = None):
        url = url if url is not None else clean_url(os.environ.get("DATABASE_URL", ""))
        self.pg = url.startswith(("postgres://", "postgresql://"))
        self.lock = threading.RLock()
        self.changes = 0  # writes so far; lets the reminder loop leave a sleeping database alone
        if self.pg:
            import psycopg
            from psycopg.rows import dict_row
            self._psycopg = psycopg
            self._url, self._dict_row = url, dict_row
            self.db = psycopg.connect(url, row_factory=dict_row, autocommit=True, connect_timeout=15)
            for stmt in [x for x in _pg_schema(SCHEMA).split(";") if x.strip()]:
                self.db.execute(stmt)
            for col in NEW_COLUMNS:  # columns added after the first deploy
                self.db.execute(f"ALTER TABLE conversations ADD COLUMN IF NOT EXISTS {col}")
        else:
            self.db = sqlite3.connect(path, check_same_thread=False)
            self.db.row_factory = sqlite3.Row
            with self.lock:
                self.db.executescript(SCHEMA)
                have = {r[1] for r in self.db.execute("PRAGMA table_info(conversations)")}
                for col in NEW_COLUMNS:
                    if col.split()[0] not in have:
                        self.db.execute(f"ALTER TABLE conversations ADD COLUMN {col}")

    def _sql(self, sql: str) -> str:
        if not self.pg:
            return sql
        sql = sql.replace("INSERT OR IGNORE INTO optouts VALUES (?,?)",
                          "INSERT INTO optouts VALUES (?,?) ON CONFLICT DO NOTHING")
        return sql.replace("?", "%s")

    def _x(self, sql: str, args=()) -> _Result:
        with self.lock:
            self.changes += not sql.startswith("SELECT")
            if self.pg:
                for attempt in range(2):  # reconnect once if the server dropped us
                    try:
                        cur = self.db.execute(self._sql(sql), tuple(args))
                        return _Result(cur.fetchall() if cur.description else [])
                    except self._psycopg.OperationalError:
                        if attempt:
                            raise
                        self.db = self._psycopg.connect(self._url, row_factory=self._dict_row,
                                                        autocommit=True, connect_timeout=15)
            cur = self.db.execute(sql, args)
            self.db.commit()
            return _Result(cur.fetchall())

    # conversations
    def create_conv(self, row: dict) -> None:
        row = {**row, "created_at": now_iso(), "updated_at": now_iso()}
        for k in ("pending", "outcome"):
            row[k] = json.dumps(row.get(k)) if row.get(k) is not None else None
        cols = ",".join(row)
        self._x(f"INSERT INTO conversations ({cols}) VALUES ({','.join('?' * len(row))})",
                tuple(row.values()))

    def get_conv(self, conv_id: str) -> Optional[dict]:
        r = self._x("SELECT * FROM conversations WHERE id=?", (conv_id,)).fetchone()
        return _row(r)

    def open_conv_for_awb(self, awb: str) -> Optional[dict]:
        r = self._x("SELECT * FROM conversations WHERE awb=? ORDER BY created_at DESC LIMIT 1",
                    (awb,)).fetchone()
        return _row(r)

    def conv_for_wa(self, wa_hash: str) -> Optional[dict]:
        """The latest chat of this WhatsApp phone."""
        r = self._x("SELECT * FROM conversations WHERE wa_hash=? ORDER BY created_at DESC, updated_at DESC LIMIT 1",
                    (wa_hash,)).fetchone()
        return _row(r)

    def update_conv(self, conv_id: str, **fields: Any) -> None:
        for k in ("pending", "outcome"):
            if k in fields:
                fields[k] = json.dumps(fields[k]) if fields[k] is not None else None
        fields["updated_at"] = now_iso()
        sets = ",".join(f"{k}=?" for k in fields)
        self._x(f"UPDATE conversations SET {sets} WHERE id=?", (*fields.values(), conv_id))

    def list_convs(self, state: Optional[str] = None, reason: Optional[str] = None,
                   brand: Optional[str] = None, language: Optional[str] = None,
                   q: Optional[str] = None, limit: int = 200) -> list[dict]:
        sql, args = "SELECT * FROM conversations WHERE 1=1", []
        for col, val in (("state", state), ("reason_code", reason), ("brand", brand),
                         ("language", language)):
            if val:
                sql += f" AND {col}=?"
                args.append(val)
        if q:
            sql += " AND (awb LIKE ? OR id LIKE ?)"
            args += [f"%{q}%", f"%{q}%"]
        sql += " ORDER BY updated_at DESC LIMIT ?"
        args.append(limit)
        return [_row(r) for r in self._x(sql, args).fetchall()]

    def all_convs(self) -> list[dict]:
        return [_row(r) for r in self._x("SELECT * FROM conversations").fetchall()]

    # messages
    def add_msg(self, conv_id: str, sender: str, text: str) -> None:
        self._x("INSERT INTO messages (conv_id, ts, sender, text) VALUES (?,?,?,?)",
                (conv_id, now_iso(), sender, text))

    def delete_agent_messages(self, conv_id: str) -> None:
        self._x("DELETE FROM messages WHERE conv_id=? AND sender='agent'", (conv_id,))

    def messages(self, conv_id: str) -> list[dict]:
        return [dict(r) for r in self._x(
            "SELECT ts, sender, text FROM messages WHERE conv_id=? ORDER BY id", (conv_id,))]

    # timeline
    def event(self, awb: str, conv_id: Optional[str], kind: str, detail: Any = None) -> None:
        self._x("INSERT INTO timeline (awb, conv_id, ts, kind, detail) VALUES (?,?,?,?,?)",
                (awb, conv_id, now_iso(), kind, json.dumps(detail, ensure_ascii=False)))

    def timeline(self, awb: str) -> list[dict]:
        out = []
        for r in self._x("SELECT ts, kind, detail, conv_id FROM timeline WHERE awb=? ORDER BY id",
                         (awb,)):
            d = dict(r)
            d["detail"] = json.loads(d["detail"]) if d["detail"] else None
            out.append(d)
        return out

    def recent_events(self, limit: int = 30) -> list[dict]:
        out = []
        for r in self._x("SELECT awb, conv_id, ts, kind, detail FROM timeline ORDER BY id DESC LIMIT ?", (limit,)):
            d = dict(r)
            d["detail"] = json.loads(d["detail"]) if d["detail"] else None
            out.append(d)
        return out

    # opt-outs
    def opt_out(self, phone_hash: str) -> None:
        self._x("INSERT OR IGNORE INTO optouts VALUES (?,?)", (phone_hash, now_iso()))

    def is_opted_out(self, phone_hash: str) -> bool:
        return self._x("SELECT 1 FROM optouts WHERE phone_hash=?", (phone_hash,)).fetchone() is not None


def _pg_schema(schema: str) -> str:
    return (schema.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "BIGSERIAL PRIMARY KEY")
            .replace("llm_cost_inr REAL", "llm_cost_inr DOUBLE PRECISION")
            .replace("cod_amount REAL", "cod_amount DOUBLE PRECISION"))


def _row(r) -> Optional[dict]:
    if r is None:
        return None
    d = dict(r)
    for k in ("pending", "outcome"):
        d[k] = json.loads(d[k]) if d.get(k) else None
    return d
