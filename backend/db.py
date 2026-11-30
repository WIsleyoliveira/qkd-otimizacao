"""Persistência em SQLite (arquivo data/qkd.db)."""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

DB_PATH = os.environ.get("QKD_DB_PATH", os.path.join(os.path.dirname(__file__), "..", "data", "qkd.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS simulacoes (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    criado_em     TEXT    NOT NULL,
    nome          TEXT    NOT NULL,
    preset        TEXT,
    L_km          REAL    NOT NULL,
    eta_bob       REAL    NOT NULL,
    alpha         REAL    NOT NULL,
    Y0            REAL    NOT NULL,
    e_d           REAL    NOT NULL,
    f             REAL    NOT NULL,
    q             REAL    NOT NULL,
    rep_rate_mhz  REAL    NOT NULL,
    mu_otimo      REAL    NOT NULL,
    R_otimo       REAL    NOT NULL,
    taxa_kbps     REAL    NOT NULL,
    viavel        INTEGER NOT NULL,
    L_max_km      REAL,
    detalhes_json TEXT
);
"""

COLUMNS = ["id", "criado_em", "nome", "preset", "L_km", "eta_bob", "alpha", "Y0", "e_d", "f", "q",
           "rep_rate_mhz", "mu_otimo", "R_otimo", "taxa_kbps", "viavel", "L_max_km"]


def _path():
    p = os.path.abspath(os.environ.get("QKD_DB_PATH", DB_PATH))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p


@contextmanager
def conn():
    c = sqlite3.connect(_path())
    c.row_factory = sqlite3.Row
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init():
    with conn() as c:
        c.executescript(SCHEMA)


def insert(rec: dict) -> int:
    rec = {**rec}
    rec.setdefault("criado_em", datetime.now(timezone.utc).isoformat(timespec="seconds"))
    det = rec.pop("detalhes", None)
    rec["detalhes_json"] = json.dumps(det, ensure_ascii=False) if det is not None else None
    rec.pop("id", None)
    keys = [k for k in COLUMNS[1:] if k in rec] + ["detalhes_json"]
    with conn() as c:
        cur = c.execute(
            f"INSERT INTO simulacoes ({','.join(keys)}) VALUES ({','.join('?' * len(keys))})",
            [rec.get(k) for k in keys],
        )
        return int(cur.lastrowid)


def list_all(limit: int = 500) -> list[dict]:
    with conn() as c:
        rows = c.execute(f"SELECT {','.join(COLUMNS)} FROM simulacoes ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get(sim_id: int) -> dict | None:
    with conn() as c:
        r = c.execute("SELECT * FROM simulacoes WHERE id=?", (sim_id,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["detalhes"] = json.loads(d.pop("detalhes_json") or "null")
    return d


def delete(sim_id: int) -> bool:
    with conn() as c:
        return c.execute("DELETE FROM simulacoes WHERE id=?", (sim_id,)).rowcount > 0
