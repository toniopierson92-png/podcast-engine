"""Base SQLite : utilisateurs, crédits (avec journal), tâches de génération.

SQLite suffit pour démarrer (un seul serveur). Toutes les requêtes passent par cette
classe : passer à PostgreSQL / Cloud SQL plus tard ne touchera que ce fichier.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    credits INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id),
    job_id TEXT,
    delta INTEGER NOT NULL,
    reason TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    kind TEXT NOT NULL,              -- generate | revoice
    status TEXT NOT NULL,            -- queued | running | done | failed | refused | cancelled
    request TEXT NOT NULL,           -- paramètres (JSON)
    progress TEXT NOT NULL DEFAULT '[]',
    episode_id TEXT,
    source_episode_id TEXT,          -- pour revoice
    reserved_credits INTEGER NOT NULL DEFAULT 0,
    charged_credits INTEGER,
    cost_usd REAL,
    error TEXT,
    created_at REAL NOT NULL,
    started_at REAL,
    finished_at REAL
);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status, created_at);
CREATE INDEX IF NOT EXISTS jobs_user ON jobs(user_id, created_at);
CREATE TABLE IF NOT EXISTS episodes (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    job_id TEXT NOT NULL,
    title TEXT NOT NULL,
    duration_s REAL,
    created_at REAL NOT NULL
);
"""


class InsufficientCredits(Exception):
    pass


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Database:
    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.executescript(SCHEMA)

    @contextmanager
    def tx(self):
        with self._lock:
            self._conn.execute("BEGIN IMMEDIATE")
            try:
                yield self._conn
                self._conn.execute("COMMIT")
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise

    def _one(self, sql: str, args=()) -> dict | None:
        with self._lock:
            row = self._conn.execute(sql, args).fetchone()
        return dict(row) if row else None

    def _all(self, sql: str, args=()) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, args).fetchall()]

    # --- Utilisateurs et crédits -------------------------------------------------------

    def create_user(self, name: str, credits: int) -> tuple[dict, str]:
        """Crée un utilisateur. Le jeton n'est renvoyé qu'ici : seule son empreinte est stockée."""
        token = "pk_" + secrets.token_urlsafe(32)
        uid = "usr_" + uuid.uuid4().hex[:16]
        now = time.time()
        with self.tx() as c:
            c.execute("INSERT INTO users (id, name, token_hash, credits, created_at) VALUES (?,?,?,?,?)",
                      (uid, name, hash_token(token), credits, now))
            c.execute("INSERT INTO ledger (user_id, delta, reason, created_at) VALUES (?,?,?,?)",
                      (uid, credits, "crédits initiaux", now))
        return self.get_user(uid), token

    def get_user(self, uid: str) -> dict | None:
        return self._one("SELECT id, name, credits, created_at FROM users WHERE id=?", (uid,))

    def user_by_token(self, token: str) -> dict | None:
        return self._one("SELECT id, name, credits, created_at FROM users WHERE token_hash=?",
                         (hash_token(token),))

    def add_credits(self, uid: str, delta: int, reason: str, job_id: str | None = None) -> dict:
        with self.tx() as c:
            cur = c.execute("UPDATE users SET credits = credits + ? WHERE id=?", (delta, uid))
            if cur.rowcount == 0:
                raise KeyError(uid)
            c.execute("INSERT INTO ledger (user_id, job_id, delta, reason, created_at) VALUES (?,?,?,?,?)",
                      (uid, job_id, delta, reason, time.time()))
        return self.get_user(uid)

    def ledger(self, uid: str, limit: int = 50) -> list[dict]:
        return self._all("SELECT job_id, delta, reason, created_at FROM ledger WHERE user_id=? "
                         "ORDER BY id DESC LIMIT ?", (uid, limit))

    # --- Tâches ------------------------------------------------------------------------

    def create_job(self, uid: str, kind: str, request: dict, reserve: int,
                   source_episode_id: str | None = None) -> dict:
        """Crée une tâche et réserve les crédits estimés, de façon atomique."""
        jid = "job_" + uuid.uuid4().hex[:16]
        now = time.time()
        with self.tx() as c:
            cur = c.execute("UPDATE users SET credits = credits - ? WHERE id=? AND credits >= ?",
                            (reserve, uid, reserve))
            if cur.rowcount == 0:
                raise InsufficientCredits()
            c.execute("INSERT INTO ledger (user_id, job_id, delta, reason, created_at) VALUES (?,?,?,?,?)",
                      (uid, jid, -reserve, "réservation", now))
            c.execute("INSERT INTO jobs (id, user_id, kind, status, request, reserved_credits, "
                      "source_episode_id, created_at) VALUES (?,?,?,?,?,?,?,?)",
                      (jid, uid, kind, "queued", json.dumps(request, ensure_ascii=False), reserve,
                       source_episode_id, now))
        return self.get_job(jid)

    def get_job(self, jid: str) -> dict | None:
        job = self._one("SELECT * FROM jobs WHERE id=?", (jid,))
        if job:
            job["request"] = json.loads(job["request"])
            job["progress"] = json.loads(job["progress"])
        return job

    def list_jobs(self, uid: str, limit: int = 50) -> list[dict]:
        jobs = self._all("SELECT * FROM jobs WHERE user_id=? ORDER BY created_at DESC LIMIT ?", (uid, limit))
        for j in jobs:
            j["request"] = json.loads(j["request"])
            j["progress"] = json.loads(j["progress"])
        return jobs

    def queue_position(self, jid: str) -> int | None:
        job = self._one("SELECT status, created_at FROM jobs WHERE id=?", (jid,))
        if not job or job["status"] != "queued":
            return None
        row = self._one("SELECT COUNT(*) AS n FROM jobs WHERE status='queued' AND created_at < ?",
                        (job["created_at"],))
        return row["n"] + 1

    def claim_next_job(self) -> dict | None:
        with self.tx() as c:
            row = c.execute("SELECT id FROM jobs WHERE status='queued' ORDER BY created_at LIMIT 1").fetchone()
            if not row:
                return None
            c.execute("UPDATE jobs SET status='running', started_at=? WHERE id=?", (time.time(), row["id"]))
        return self.get_job(row["id"])

    def append_progress(self, jid: str, message: str) -> None:
        with self.tx() as c:
            row = c.execute("SELECT progress FROM jobs WHERE id=?", (jid,)).fetchone()
            items = json.loads(row["progress"]) if row else []
            items.append({"t": round(time.time(), 1), "message": message})
            c.execute("UPDATE jobs SET progress=? WHERE id=?", (json.dumps(items[-200:], ensure_ascii=False), jid))

    def finish_job(self, jid: str, *, status: str, cost_usd: float | None, charged: int,
                   episode: dict | None = None, error: str | None = None) -> dict:
        """Termine une tâche : facture le coût réel et rend le reste de la réservation."""
        now = time.time()
        with self.tx() as c:
            job = c.execute("SELECT user_id, reserved_credits FROM jobs WHERE id=?", (jid,)).fetchone()
            refund = job["reserved_credits"] - charged
            if refund:
                c.execute("UPDATE users SET credits = credits + ? WHERE id=?", (refund, job["user_id"]))
                c.execute("INSERT INTO ledger (user_id, job_id, delta, reason, created_at) VALUES (?,?,?,?,?)",
                          (job["user_id"], jid, refund,
                           "remboursement" if status != "done" else "ajustement au coût réel", now))
            episode_id = None
            if episode:
                episode_id = episode["id"]
                c.execute("INSERT INTO episodes (id, user_id, job_id, title, duration_s, created_at) "
                          "VALUES (?,?,?,?,?,?)", (episode_id, job["user_id"], jid, episode["title"],
                                                   episode.get("duration_s"), now))
            c.execute("UPDATE jobs SET status=?, cost_usd=?, charged_credits=?, episode_id=?, error=?, "
                      "finished_at=? WHERE id=?", (status, cost_usd, charged, episode_id, error, now, jid))
        return self.get_job(jid)

    def cancel_job(self, jid: str) -> bool:
        job = self._one("SELECT status FROM jobs WHERE id=?", (jid,))
        if not job or job["status"] != "queued":
            return False
        self.finish_job(jid, status="cancelled", cost_usd=0.0, charged=0)
        return True

    def requeue_interrupted(self) -> int:
        """Au démarrage : les tâches restées « running » (serveur arrêté) repartent en file.
        Grâce au cache, elles reprennent là où elles s'étaient arrêtées."""
        with self.tx() as c:
            cur = c.execute("UPDATE jobs SET status='queued', started_at=NULL WHERE status='running'")
            return cur.rowcount

    # --- Épisodes ----------------------------------------------------------------------

    def get_episode(self, eid: str) -> dict | None:
        return self._one("SELECT * FROM episodes WHERE id=?", (eid,))

    def list_episodes(self, uid: str, limit: int = 50) -> list[dict]:
        return self._all("SELECT * FROM episodes WHERE user_id=? ORDER BY created_at DESC LIMIT ?",
                         (uid, limit))
