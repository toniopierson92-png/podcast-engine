"""Base SQLite : utilisateurs, jetons (avec journal), tâches de génération.

Jetons : `monthly_tokens` (ceux de la formule, remis à niveau chaque mois, sans report) et
`credits` (jetons offerts ou achetés, qui ne se périment pas). Les jetons du mois partent
en premier.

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
CREATE TABLE IF NOT EXISTS saves (
    user_id TEXT NOT NULL, episode_id TEXT NOT NULL, created_at REAL NOT NULL,
    PRIMARY KEY (user_id, episode_id)
);
CREATE TABLE IF NOT EXISTS listens (
    user_id TEXT NOT NULL, episode_id TEXT NOT NULL,
    position_s REAL NOT NULL DEFAULT 0, completed INTEGER NOT NULL DEFAULT 0, updated_at REAL NOT NULL,
    PRIMARY KEY (user_id, episode_id)
);
CREATE TABLE IF NOT EXISTS follows (
    follower_id TEXT NOT NULL, followee_id TEXT NOT NULL, created_at REAL NOT NULL,
    PRIMARY KEY (follower_id, followee_id)
);
CREATE TABLE IF NOT EXISTS blocks (
    user_id TEXT NOT NULL, blocked_id TEXT NOT NULL, created_at REAL NOT NULL,
    PRIMARY KEY (user_id, blocked_id)
);
CREATE TABLE IF NOT EXISTS feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL, screen TEXT NOT NULL, episode_id TEXT, position_s REAL,
    text TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS playlists (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL, name TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS playlist_items (
    playlist_id TEXT NOT NULL, episode_id TEXT NOT NULL, added_at REAL NOT NULL,
    PRIMARY KEY (playlist_id, episode_id)
);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    episode_id TEXT NOT NULL, reporter_id TEXT NOT NULL, reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',   -- open | restored | removed
    created_at REAL NOT NULL,
    UNIQUE (episode_id, reporter_id)
);
"""

# Colonnes ajoutées après la première version : ajoutées aux bases existantes au démarrage.
MIGRATIONS = {
    "users": {"plan": "TEXT NOT NULL DEFAULT 'gratuit'",
              "monthly_tokens": "INTEGER NOT NULL DEFAULT 0",
              "tokens_month": "TEXT NOT NULL DEFAULT ''"},
    "jobs": {"reserved_monthly": "INTEGER NOT NULL DEFAULT 0"},
    "episodes": {
        "subject": "TEXT NOT NULL DEFAULT ''",
        "category": "TEXT NOT NULL DEFAULT 'autres'",
        "keyword": "TEXT NOT NULL DEFAULT ''",
        "format": "TEXT NOT NULL DEFAULT ''",
        "level": "TEXT NOT NULL DEFAULT ''",
        "duration_min": "INTEGER NOT NULL DEFAULT 0",
        "is_public": "INTEGER NOT NULL DEFAULT 1",
        "status": "TEXT NOT NULL DEFAULT 'visible'",  # visible | hidden (signalé) | removed
        "listens": "INTEGER NOT NULL DEFAULT 0",
        "search_text": "TEXT NOT NULL DEFAULT ''",
        "topic_type": "TEXT NOT NULL DEFAULT 'standard'",
    },
}



class InsufficientCredits(Exception):
    pass


def current_month(t: float | None = None) -> str:
    return time.strftime("%Y-%m", time.gmtime(t if t is not None else time.time()))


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
        for table, cols in MIGRATIONS.items():
            existing = {r["name"] for r in self._conn.execute(f"PRAGMA table_info({table})")}
            for col, decl in cols.items():
                if col not in existing:
                    self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
        self._conn.execute("CREATE INDEX IF NOT EXISTS episodes_feed ON episodes(is_public, status, created_at)")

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

    def create_user(self, name: str, credits: int, plan: str = "gratuit") -> tuple[dict, str]:
        """Crée un utilisateur. Le jeton n'est renvoyé qu'ici : seule son empreinte est stockée."""
        token = "pk_" + secrets.token_urlsafe(32)
        uid = "usr_" + uuid.uuid4().hex[:16]
        now = time.time()
        with self.tx() as c:
            c.execute("INSERT INTO users (id, name, token_hash, credits, plan, created_at) VALUES (?,?,?,?,?,?)",
                      (uid, name, hash_token(token), credits, plan, now))
            c.execute("INSERT INTO ledger (user_id, delta, reason, created_at) VALUES (?,?,?,?)",
                      (uid, credits, "jetons offerts", now))
        return self.get_user(uid), token

    def get_user(self, uid: str) -> dict | None:
        return self._one("SELECT id, name, credits, monthly_tokens, tokens_month, plan, created_at FROM users WHERE id=?", (uid,))

    def user_by_token(self, token: str) -> dict | None:
        return self._one("SELECT id, name, credits, monthly_tokens, tokens_month, plan, created_at FROM users WHERE token_hash=?",
                         (hash_token(token),))

    def rename_user(self, uid: str, name: str) -> None:
        with self.tx() as c:
            c.execute("UPDATE users SET name=? WHERE id=?", (name, uid))

    def delete_user(self, uid: str) -> None:
        """Suppression de compte demandée depuis l'appli : le jeton ne marche plus, les épisodes sont retirés
        et les données personnelles (playlists, écoutes, abonnements, enregistrés) sont effacées."""
        with self.tx() as c:
            c.execute("UPDATE users SET name='Compte supprimé', token_hash=?, credits=0, monthly_tokens=0 WHERE id=?",
                      ("deleted:" + secrets.token_hex(16), uid))
            c.execute("UPDATE episodes SET status='removed', is_public=0 WHERE user_id=?", (uid,))
            c.execute("DELETE FROM playlist_items WHERE playlist_id IN (SELECT id FROM playlists WHERE user_id=?)", (uid,))
            c.execute("DELETE FROM playlists WHERE user_id=?", (uid,))
            c.execute("DELETE FROM saves WHERE user_id=?", (uid,))
            c.execute("DELETE FROM listens WHERE user_id=?", (uid,))
            c.execute("DELETE FROM follows WHERE follower_id=? OR followee_id=?", (uid, uid))
            c.execute("DELETE FROM blocks WHERE user_id=?", (uid,))

    def add_credits(self, uid: str, delta: int, reason: str, job_id: str | None = None) -> dict:
        with self.tx() as c:
            cur = c.execute("UPDATE users SET credits = credits + ? WHERE id=?", (delta, uid))
            if cur.rowcount == 0:
                raise KeyError(uid)
            c.execute("INSERT INTO ledger (user_id, job_id, delta, reason, created_at) VALUES (?,?,?,?,?)",
                      (uid, job_id, delta, reason, time.time()))
        return self.get_user(uid)

    def refresh_monthly(self, uid: str, allowance: int, force: bool = False) -> dict:
        """Remet les jetons du mois au niveau de la formule au premier passage de chaque mois.
        (Avec les achats intégrés, ce sera à la date de renouvellement de l'abonnement.)"""
        month = current_month()
        with self.tx() as c:
            row = c.execute("SELECT tokens_month FROM users WHERE id=?", (uid,)).fetchone()
            if row and (force or row["tokens_month"] != month):
                c.execute("UPDATE users SET monthly_tokens=?, tokens_month=? WHERE id=?", (allowance, month, uid))
                if allowance:
                    c.execute("INSERT INTO ledger (user_id, delta, reason, created_at) VALUES (?,?,?,?)",
                              (uid, allowance, f"jetons du mois {month}", time.time()))
        return self.get_user(uid)

    def ledger(self, uid: str, limit: int = 50) -> list[dict]:
        return self._all("SELECT job_id, delta, reason, created_at FROM ledger WHERE user_id=? "
                         "ORDER BY id DESC LIMIT ?", (uid, limit))

    # --- Tâches ------------------------------------------------------------------------

    def create_job(self, uid: str, kind: str, request: dict, reserve: int,
                   source_episode_id: str | None = None) -> dict:
        """Crée une tâche et prélève ses jetons (ceux du mois d'abord), de façon atomique."""
        jid = "job_" + uuid.uuid4().hex[:16]
        now = time.time()
        with self.tx() as c:
            u = c.execute("SELECT monthly_tokens, credits FROM users WHERE id=?", (uid,)).fetchone()
            if not u or u["monthly_tokens"] + u["credits"] < reserve:
                raise InsufficientCredits()
            from_month = min(u["monthly_tokens"], reserve)
            c.execute("UPDATE users SET monthly_tokens = monthly_tokens - ?, credits = credits - ? WHERE id=?",
                      (from_month, reserve - from_month, uid))
            c.execute("INSERT INTO ledger (user_id, job_id, delta, reason, created_at) VALUES (?,?,?,?,?)",
                      (uid, jid, -reserve, "épisode" if kind == "generate" else "changement de voix", now))
            c.execute("INSERT INTO jobs (id, user_id, kind, status, request, reserved_credits, reserved_monthly, "
                      "source_episode_id, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                      (jid, uid, kind, "queued", json.dumps(request, ensure_ascii=False), reserve,
                       from_month, source_episode_id, now))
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
        """Termine une tâche. Les jetons ne sont dus que si l'épisode est livré : sinon ils sont
        rendus (ceux du mois dans le mois, ou en jetons durables si le mois est passé)."""
        now = time.time()
        with self.tx() as c:
            job = c.execute("SELECT user_id, reserved_credits, reserved_monthly, created_at FROM jobs WHERE id=?",
                            (jid,)).fetchone()
            refund = job["reserved_credits"] - charged
            if refund > 0:
                monthly = min(job["reserved_monthly"], refund)
                if current_month(job["created_at"]) != current_month():
                    monthly = 0
                c.execute("UPDATE users SET monthly_tokens = monthly_tokens + ?, credits = credits + ? WHERE id=?",
                          (monthly, refund - monthly, job["user_id"]))
                c.execute("INSERT INTO ledger (user_id, job_id, delta, reason, created_at) VALUES (?,?,?,?,?)",
                          (job["user_id"], jid, refund, "remboursement", now))
            episode_id = None
            if episode:
                episode_id = episode["id"]
                c.execute("INSERT INTO episodes (id, user_id, job_id, title, duration_s, created_at, subject, "
                          "category, keyword, format, level, duration_min, is_public, search_text, topic_type) "
                          "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (episode_id, job["user_id"], jid, episode["title"], episode.get("duration_s"), now,
                           episode.get("subject", ""), episode.get("category", "autres"),
                           episode.get("keyword", ""), episode.get("format", ""), episode.get("level", ""),
                           episode.get("duration_min", 0), 1 if episode.get("is_public", True) else 0,
                           episode.get("search_text", ""), episode.get("topic_type", "standard")))
            c.execute("UPDATE jobs SET status=?, cost_usd=?, charged_credits=?, episode_id=?, error=?, "
                      "finished_at=? WHERE id=?", (status, cost_usd, charged, episode_id, error, now, jid))
        return self.get_job(jid)

    def import_episode(self, uid: str, episode: dict) -> None:
        """Ajoute un épisode déjà généré (hors file d'attente), par exemple un essai du moteur."""
        with self.tx() as c:
            c.execute("INSERT INTO episodes (id, user_id, job_id, title, duration_s, created_at, subject, "
                      "category, keyword, format, level, duration_min, is_public, search_text, topic_type) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (episode["id"], uid, "import", episode["title"], episode.get("duration_s"),
                       episode.get("created_at") or time.time(), episode.get("subject", ""),
                       episode.get("category", "autres"), episode.get("keyword", ""), episode.get("format", ""),
                       episode.get("level", ""), episode.get("duration_min", 0),
                       1 if episode.get("is_public", True) else 0, episode.get("search_text", ""),
                       episode.get("topic_type", "standard")))

    # --- Remarques de bêta ---------------------------------------------------------------

    def add_feedback(self, uid: str, screen: str, text: str, episode_id: str | None,
                     position_s: float | None) -> dict:
        with self.tx() as c:
            cur = c.execute("INSERT INTO feedback (user_id, screen, episode_id, position_s, text, created_at) "
                            "VALUES (?,?,?,?,?,?)", (uid, screen, episode_id, position_s, text, time.time()))
        return self._one("SELECT * FROM feedback WHERE id=?", (cur.lastrowid,))

    def list_feedback(self, limit: int = 200) -> list[dict]:
        return self._all("SELECT f.*, e.title AS episode_title FROM feedback f "
                         "LEFT JOIN episodes e ON e.id=f.episode_id ORDER BY f.id DESC LIMIT ?", (limit,))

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

    # --- Formules ----------------------------------------------------------------------

    def set_plan(self, uid: str, plan: str) -> dict:
        with self.tx() as c:
            if c.execute("UPDATE users SET plan=? WHERE id=?", (plan, uid)).rowcount == 0:
                raise KeyError(uid)
        return self.get_user(uid)

    # --- Feed, recherche et vie sociale ------------------------------------------------

    def _visible_clause(self, viewer: str | None) -> tuple[str, list]:
        """Épisodes publics, non masqués, hors auteurs bloqués par le lecteur."""
        sql = "e.is_public=1 AND e.status='visible'"
        args: list = []
        if viewer:
            sql += " AND e.user_id NOT IN (SELECT blocked_id FROM blocks WHERE user_id=?)"
            args.append(viewer)
        return sql, args

    def _episode_rows(self, where: str, args: list, order: str, limit: int, offset: int,
                      viewer: str | None) -> list[dict]:
        sql = (
            "SELECT e.*, u.name AS author_name, "
            "EXISTS(SELECT 1 FROM saves s WHERE s.user_id=? AND s.episode_id=e.id) AS saved, "
            "(SELECT position_s FROM listens l WHERE l.user_id=? AND l.episode_id=e.id) AS position_s "
            f"FROM episodes e JOIN users u ON u.id=e.user_id WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?"
        )
        return self._all(sql, [viewer, viewer, *args, limit, offset])

    def feed(self, viewer: str, tab: str, category: str | None, limit: int, offset: int) -> list[dict]:
        where, args = self._visible_clause(viewer)
        if category:
            where += " AND e.category=?"
            args.append(category)
        if tab == "abonnements":
            where += " AND e.user_id IN (SELECT followee_id FROM follows WHERE follower_id=?)"
            args.append(viewer)
        if tab == "feed":
            # Popularité qui s'estompe avec le temps : écoutes / (âge en heures + 2)^1.5.
            now = time.time()
            rows = self._episode_rows(where, args, "e.created_at DESC", 500, 0, viewer)
            rows.sort(key=lambda r: (r["listens"] + 1) / (((now - r["created_at"]) / 3600 + 2) ** 1.5),
                      reverse=True)
            return rows[offset:offset + limit]
        return self._episode_rows(where, args, "e.created_at DESC", limit, offset, viewer)

    def search(self, viewer: str, query: str, category: str | None, limit: int, offset: int) -> list[dict]:
        where, args = self._visible_clause(viewer)
        for word in query.split()[:6]:
            where += " AND e.search_text LIKE ?"
            args.append(f"%{word}%")
        if category:
            where += " AND e.category=?"
            args.append(category)
        return self._episode_rows(where, args, "e.listens DESC, e.created_at DESC", limit, offset, viewer)

    def similar(self, viewer: str, words: set[str], *, min_score: float, limit: int, max_age_s: float,
                news_max_age_s: float, query_is_news: bool = False) -> list[dict]:
        """Épisodes publics qui traitent déjà le sujet : part des mots du sujet présents dans
        l'épisode (sujet, titre, mot-clé et notions associées)."""
        if not words:
            return []
        from podcast_engine.text_utils import topic_words

        now = time.time()
        where, args = self._visible_clause(viewer)
        where += " AND e.created_at >= ? AND (" + " OR ".join("e.search_text LIKE ?" for _ in words) + ")"
        args += [now - max_age_s, *[f"%{w}%" for w in sorted(words)]]
        scored = []
        for row in self._episode_rows(where, args, "e.created_at DESC", 300, 0, viewer):
            age = now - row["created_at"]
            if (query_is_news or row["topic_type"] == "actualite") and age > news_max_age_s:
                continue
            matched = len(words & topic_words(row["search_text"]))
            score = matched / len(words)
            # Au moins deux mots en commun (ou tous, pour un sujet d'un seul mot) : un mot
            # générique seul (« guerre », « chute », « histoire ») ne suffit pas.
            if score >= min_score and matched >= min(2, len(words)):
                scored.append({**row, "score": round(score, 2)})
        scored.sort(key=lambda r: (r["score"], r["listens"]), reverse=True)
        return scored[:limit]

    def category_counts(self) -> dict[str, int]:
        rows = self._all("SELECT category, COUNT(*) AS n FROM episodes WHERE is_public=1 AND status='visible' "
                         "GROUP BY category")
        return {r["category"]: r["n"] for r in rows}

    def episode_for(self, eid: str, viewer: str) -> dict | None:
        """Un épisode tel que le lecteur peut le voir : le sien, ou un épisode public visible."""
        rows = self._episode_rows("e.id=? AND (e.user_id=? OR (e.is_public=1 AND e.status='visible' AND "
                                  "e.user_id NOT IN (SELECT blocked_id FROM blocks WHERE user_id=?)))",
                                  [eid, viewer, viewer], "e.created_at", 1, 0, viewer)
        return rows[0] if rows else None

    def my_episodes(self, uid: str, limit: int, offset: int) -> list[dict]:
        return self._episode_rows("e.user_id=? AND e.status!='removed'", [uid], "e.created_at DESC",
                                  limit, offset, uid)

    def saved_episodes(self, uid: str, limit: int, offset: int) -> list[dict]:
        where, args = self._visible_clause(uid)
        where = f"e.id IN (SELECT episode_id FROM saves WHERE user_id=?) AND (({where}) OR e.user_id=?)"
        return self._episode_rows(where, [uid, *args, uid], "e.created_at DESC", limit, offset, uid)

    def set_public(self, eid: str, uid: str, public: bool) -> bool:
        with self.tx() as c:
            return c.execute("UPDATE episodes SET is_public=? WHERE id=? AND user_id=?",
                             (1 if public else 0, eid, uid)).rowcount > 0

    def delete_episode(self, eid: str, uid: str) -> bool:
        with self.tx() as c:
            return c.execute("UPDATE episodes SET status='removed', is_public=0 WHERE id=? AND user_id=?",
                             (eid, uid)).rowcount > 0

    def save(self, uid: str, eid: str, on: bool) -> None:
        with self.tx() as c:
            if on:
                c.execute("INSERT OR IGNORE INTO saves (user_id, episode_id, created_at) VALUES (?,?,?)",
                          (uid, eid, time.time()))
            else:
                c.execute("DELETE FROM saves WHERE user_id=? AND episode_id=?", (uid, eid))

    # --- Playlists (privées : chacun range ses épisodes) ---------------------------------

    def playlists(self, uid: str, episode_id: str | None = None) -> list[dict]:
        """Playlists de l'utilisateur, avec leur nombre d'épisodes, la catégorie et le mot-clé du dernier
        ajout (pour la vignette) et, si episode_id est donné, si cet épisode y est déjà."""
        return self._all(
            "SELECT p.id, p.name, p.created_at, "
            "(SELECT COUNT(*) FROM playlist_items i JOIN episodes e ON e.id=i.episode_id "
            " WHERE i.playlist_id=p.id AND e.status!='removed') AS count, "
            "(SELECT e.category FROM playlist_items i JOIN episodes e ON e.id=i.episode_id "
            " WHERE i.playlist_id=p.id AND e.status!='removed' ORDER BY i.added_at DESC LIMIT 1) AS category, "
            "(SELECT e.keyword FROM playlist_items i JOIN episodes e ON e.id=i.episode_id "
            " WHERE i.playlist_id=p.id AND e.status!='removed' ORDER BY i.added_at DESC LIMIT 1) AS keyword, "
            "EXISTS(SELECT 1 FROM playlist_items i WHERE i.playlist_id=p.id AND i.episode_id=?) AS contains "
            "FROM playlists p WHERE p.user_id=? ORDER BY p.created_at DESC",
            [episode_id or "", uid])

    def get_playlist(self, pid: str, uid: str) -> dict | None:
        return self._one("SELECT * FROM playlists WHERE id=? AND user_id=?", (pid, uid))

    def create_playlist(self, uid: str, name: str) -> dict:
        pid = "pl_" + secrets.token_hex(8)
        with self.tx() as c:
            c.execute("INSERT INTO playlists (id, user_id, name, created_at) VALUES (?,?,?,?)",
                      (pid, uid, name, time.time()))
        return self.get_playlist(pid, uid)

    def rename_playlist(self, pid: str, uid: str, name: str) -> bool:
        with self.tx() as c:
            return c.execute("UPDATE playlists SET name=? WHERE id=? AND user_id=?", (name, pid, uid)).rowcount > 0

    def delete_playlist(self, pid: str, uid: str) -> bool:
        with self.tx() as c:
            if c.execute("DELETE FROM playlists WHERE id=? AND user_id=?", (pid, uid)).rowcount == 0:
                return False
            c.execute("DELETE FROM playlist_items WHERE playlist_id=?", (pid,))
            return True

    def playlist_add(self, pid: str, eid: str, on: bool) -> None:
        with self.tx() as c:
            if on:
                c.execute("INSERT OR IGNORE INTO playlist_items (playlist_id, episode_id, added_at) VALUES (?,?,?)",
                          (pid, eid, time.time()))
            else:
                c.execute("DELETE FROM playlist_items WHERE playlist_id=? AND episode_id=?", (pid, eid))

    def playlist_episodes(self, pid: str, uid: str, limit: int, offset: int) -> list[dict]:
        """Épisodes d'une playlist, du plus récemment ajouté au plus ancien, s'ils sont encore visibles."""
        where, args = self._visible_clause(uid)
        where = (f"e.id IN (SELECT episode_id FROM playlist_items WHERE playlist_id=?) "
                 f"AND e.status!='removed' AND (({where}) OR e.user_id=?)")
        rows = self._episode_rows(where, [pid, *args, uid], "e.created_at DESC", 500, 0, uid)
        added = {r["episode_id"]: r["added_at"] for r in
                 self._all("SELECT episode_id, added_at FROM playlist_items WHERE playlist_id=?", (pid,))}
        rows.sort(key=lambda r: added.get(r["id"], 0), reverse=True)
        return rows[offset:offset + limit]

    def record_progress(self, uid: str, eid: str, position_s: float, completed: bool) -> None:
        """Mémorise la position d'écoute ; la première écoute d'un autre utilisateur compte une écoute."""
        with self.tx() as c:
            first = c.execute("SELECT 1 FROM listens WHERE user_id=? AND episode_id=?", (uid, eid)).fetchone() is None
            c.execute("INSERT INTO listens (user_id, episode_id, position_s, completed, updated_at) "
                      "VALUES (?,?,?,?,?) ON CONFLICT(user_id, episode_id) DO UPDATE SET "
                      "position_s=excluded.position_s, completed=MAX(completed, excluded.completed), "
                      "updated_at=excluded.updated_at",
                      (uid, eid, max(0.0, position_s), 1 if completed else 0, time.time()))
            if first:
                c.execute("UPDATE episodes SET listens = listens + 1 WHERE id=? AND user_id != ?", (eid, uid))

    def listening_seconds(self, uid: str) -> float:
        row = self._one("SELECT COALESCE(SUM(position_s), 0) AS s FROM listens WHERE user_id=?", (uid,))
        return row["s"]

    def follow(self, uid: str, other: str, on: bool) -> None:
        with self.tx() as c:
            if on:
                c.execute("INSERT OR IGNORE INTO follows (follower_id, followee_id, created_at) VALUES (?,?,?)",
                          (uid, other, time.time()))
            else:
                c.execute("DELETE FROM follows WHERE follower_id=? AND followee_id=?", (uid, other))

    def block(self, uid: str, other: str, on: bool) -> None:
        with self.tx() as c:
            if on:
                c.execute("INSERT OR IGNORE INTO blocks (user_id, blocked_id, created_at) VALUES (?,?,?)",
                          (uid, other, time.time()))
                c.execute("DELETE FROM follows WHERE follower_id=? AND followee_id=?", (uid, other))
            else:
                c.execute("DELETE FROM blocks WHERE user_id=? AND blocked_id=?", (uid, other))

    def public_profile(self, uid: str, viewer: str) -> dict | None:
        user = self._one("SELECT id, name, created_at FROM users WHERE id=?", (uid,))
        if not user:
            return None
        stats = self._one(
            "SELECT (SELECT COUNT(*) FROM episodes WHERE user_id=? AND is_public=1 AND status='visible') AS episodes, "
            "(SELECT COUNT(*) FROM follows WHERE followee_id=?) AS followers, "
            "(SELECT COUNT(*) FROM follows WHERE follower_id=?) AS following, "
            "EXISTS(SELECT 1 FROM follows WHERE follower_id=? AND followee_id=?) AS followed_by_me, "
            "EXISTS(SELECT 1 FROM blocks WHERE user_id=? AND blocked_id=?) AS blocked_by_me",
            (uid, uid, uid, viewer, uid, viewer, uid))
        return {**user, **stats}

    def report(self, eid: str, reporter: str, reason: str, threshold: int) -> bool:
        """Signale un épisode. Renvoie True si l'épisode vient d'être masqué."""
        with self.tx() as c:
            c.execute("INSERT OR IGNORE INTO reports (episode_id, reporter_id, reason, created_at) VALUES (?,?,?,?)",
                      (eid, reporter, reason, time.time()))
            n = c.execute("SELECT COUNT(*) AS n FROM reports WHERE episode_id=? AND status='open'",
                          (eid,)).fetchone()["n"]
            if n >= threshold:
                return c.execute("UPDATE episodes SET status='hidden' WHERE id=? AND status='visible'",
                                 (eid,)).rowcount > 0
        return False

    def open_reports(self) -> list[dict]:
        return self._all(
            "SELECT e.id AS episode_id, e.title, e.status, e.user_id, COUNT(r.id) AS reports, "
            "GROUP_CONCAT(r.reason, ' | ') AS reasons FROM reports r JOIN episodes e ON e.id=r.episode_id "
            "WHERE r.status='open' GROUP BY e.id ORDER BY reports DESC")

    def moderate(self, eid: str, action: str) -> bool:
        status, report_status = ("visible", "restored") if action == "restore" else ("removed", "removed")
        with self.tx() as c:
            ok = c.execute("UPDATE episodes SET status=? WHERE id=?", (status, eid)).rowcount > 0
            c.execute("UPDATE reports SET status=? WHERE episode_id=? AND status='open'", (report_status, eid))
        return ok
