"""Harcama defteri ve sonuç önbelleği (SQLite).

Gerçek (real) çağrılar faz limitine ve 100 USD toplam krediye karşı kontrol edilir.
Kontrol ve kayıt tek kilit altında yapılır (reserve), böylece paralel çağrılar limiti aşamaz.
Çağrı başarısız olursa rezervasyon geri alınır (cancel).
Mock çağrılar da "gerçekte ne tutardı" bilgisi için kaydedilir ama limitlere sayılmaz.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from .config import PHASE_LIMITS_USD, TOTAL_CREDIT_USD


class BudgetExceeded(RuntimeError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(db_path: Path) -> sqlite3.Connection:
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


class Ledger:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.lock = threading.Lock()
        conn.execute(
            """CREATE TABLE IF NOT EXISTS spend (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                mode TEXT NOT NULL,
                phase TEXT NOT NULL,
                kind TEXT NOT NULL,
                endpoint TEXT NOT NULL,
                est_usd REAL NOT NULL,
                cached INTEGER NOT NULL DEFAULT 0,
                job_id TEXT
            )"""
        )

    def spent(self, phase: str | None = None, mode: str = "real") -> float:
        sql = "SELECT COALESCE(SUM(est_usd), 0) FROM spend WHERE mode = ? AND cached = 0"
        params: list = [mode]
        if phase:
            sql += " AND phase = ?"
            params.append(phase)
        return float(self.conn.execute(sql, params).fetchone()[0])

    def job_cost(self, job_id: str, mode: str = "real") -> float:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(est_usd), 0) FROM spend WHERE job_id = ? AND mode = ? AND cached = 0",
            (job_id, mode),
        ).fetchone()
        return round(float(row[0]), 4)

    def reserve(self, *, phase: str, kind: str, endpoint: str, est_usd: float, job_id: str | None) -> int:
        """Limitleri kontrol eder ve harcamayı tek adımda yazar. Aşılırsa BudgetExceeded."""
        if phase not in PHASE_LIMITS_USD:
            raise BudgetExceeded(f"Bilinmeyen bütçe kalemi: {phase}")
        with self.lock:
            phase_spent = self.spent(phase)
            limit = PHASE_LIMITS_USD[phase]
            if phase_spent + est_usd > limit:
                raise BudgetExceeded(
                    f"'{phase}' bütçesi doldu: {phase_spent:.2f} / {limit:.2f} USD harcandı, "
                    f"bu çağrı ~{est_usd:.3f} USD tutar"
                )
            total = self.spent()
            if total + est_usd > TOTAL_CREDIT_USD:
                raise BudgetExceeded(f"Toplam kredi doldu: {total:.2f} / {TOTAL_CREDIT_USD:.2f} USD")
            cur = self.conn.execute(
                "INSERT INTO spend (ts, mode, phase, kind, endpoint, est_usd, cached, job_id) "
                "VALUES (?, 'real', ?, ?, ?, ?, 0, ?)",
                (_now(), phase, kind, endpoint, est_usd, job_id),
            )
            return int(cur.lastrowid)

    def cancel(self, row_id: int) -> None:
        with self.lock:
            self.conn.execute("DELETE FROM spend WHERE id = ?", (row_id,))

    def record(self, *, mode: str, phase: str, kind: str, endpoint: str, est_usd: float,
               job_id: str | None, cached: bool = False) -> None:
        with self.lock:
            self.conn.execute(
                "INSERT INTO spend (ts, mode, phase, kind, endpoint, est_usd, cached, job_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (_now(), mode, phase, kind, endpoint, 0.0 if cached else est_usd, int(cached), job_id),
            )

    def summary(self) -> dict:
        phases = {}
        for phase, limit in PHASE_LIMITS_USD.items():
            spent = self.spent(phase)
            phases[phase] = {
                "spent_usd": round(spent, 4),
                "limit_usd": limit,
                "remaining_usd": round(limit - spent, 4),
            }
        total = self.spent()
        by_endpoint = [
            dict(r)
            for r in self.conn.execute(
                "SELECT endpoint, COUNT(*) AS calls, ROUND(SUM(est_usd), 4) AS est_usd "
                "FROM spend WHERE mode = 'real' AND cached = 0 GROUP BY endpoint ORDER BY est_usd DESC"
            )
        ]
        return {
            "total_spent_usd": round(total, 4),
            "total_credit_usd": TOTAL_CREDIT_USD,
            "total_remaining_usd": round(TOTAL_CREDIT_USD - total, 4),
            "phases": phases,
            "by_endpoint": by_endpoint,
            "mock_would_cost_usd": round(self.spent(mode="mock"), 4),
        }


class ResultCache:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        conn.execute(
            """CREATE TABLE IF NOT EXISTS cache (
                key TEXT PRIMARY KEY,
                endpoint TEXT NOT NULL,
                result TEXT NOT NULL,
                ts TEXT NOT NULL
            )"""
        )

    def get(self, key: str) -> dict | None:
        row = self.conn.execute("SELECT result FROM cache WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, key: str, endpoint: str, result: dict) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO cache (key, endpoint, result, ts) VALUES (?, ?, ?, ?)",
            (key, endpoint, json.dumps(result, ensure_ascii=False), _now()),
        )
