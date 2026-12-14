"""File d'attente : des threads de travail prennent les tâches en attente une par une."""

from __future__ import annotations

import copy
import json
import logging
import math
import shutil
import threading
import uuid
from pathlib import Path

from podcast_engine.characters import CharacterError, apply_revoice, resolve_characters
from podcast_engine.config import Settings, load_toml, redact
from podcast_engine.models import Character, EpisodeParams
from podcast_engine.pipeline.planner import SubjectRefused
from podcast_engine.pipeline.voice import SceneSynthesisError
from podcast_engine.progress import Progress
from podcast_engine.text_utils import STOPWORDS, normalize_subject
from podcast_engine.providers.factory import build_providers
from podcast_engine.server.db import Database
from podcast_engine.server.storage import Storage

log = logging.getLogger(__name__)


def tokens_cfg() -> dict:
    return load_toml("server.toml")["tokens"]


def tokens_for(kind: str, duration_min: int, voice_quality: str) -> int:
    """Prix en jetons : 1 jeton = 5 minutes ; voix premium x2 ; changement de voix à moitié prix."""
    cfg = tokens_cfg()
    n = math.ceil(duration_min / cfg["minutes_per_token"])
    if voice_quality == "premium":
        n *= cfg["premium_voice_multiplier"]
    if kind != "generate":
        n = math.ceil(n * cfg["revoice_ratio"])
    return max(1, n)


def estimate(kind: str, duration_min: int, voice_quality: str) -> dict:
    """Jetons demandés, et coût réel estimé pour le suivi interne."""
    cfg = load_toml("server.toml")["cost_estimate"]
    if kind == "generate":
        table = cfg["usd_per_minute"]
        usd = cfg["base_usd"] + table.get(voice_quality, max(table.values())) * duration_min
    else:
        table = cfg["revoice_usd_per_minute"]
        usd = table.get(voice_quality, max(table.values())) * duration_min
    return {"tokens": tokens_for(kind, duration_min, voice_quality), "estimated_usd": round(usd, 3)}


def cover_keyword(text: str) -> str:
    """Repli quand le moteur n'a pas donné de mot-clé : le mot le plus long du sujet, sans article."""
    words = [w.strip(".,;:!?«»\"'()") for w in text.split()]
    words = [w for w in words if len(w) >= 3 and normalize_subject(w) not in STOPWORDS]
    if not words:
        return ""
    best = max(words, key=len)
    return best[:1].upper() + best[1:].lower()


def episode_from_report(eid: str, report: dict, request: dict) -> dict:
    """Fiche d'épisode (feed, recherche, bibliothèque) tirée du rapport du moteur."""
    p = report.get("params", {})
    title = report.get("title") or ""
    category = report.get("category") or "autres"
    keyword = report.get("keyword") or cover_keyword(p.get("subject", "") or title)
    return {
        "id": eid, "title": title, "duration_s": report["duration"]["actual_s"],
        "subject": p.get("subject", ""), "category": category, "keyword": keyword,
        "format": p.get("format", ""), "level": p.get("level", ""),
        "duration_min": p.get("duration_min", 0),
        "is_public": not request.get("private", False),
        "search_text": normalize_subject(" ".join([title, p.get("subject", ""), keyword,
                                                   category, *request.get("concepts", [])])),
        "topic_type": "actualite" if request.get("news") else "standard",
    }


def build_characters(req: dict) -> list[Character]:
    """Personnages d'une demande : préréglage du format, surcharges, ton et rythme globaux."""
    chars = resolve_characters(req["format"], req.get("characters") or None)
    for c in chars:
        if req.get("pace"):
            c.pace = req["pace"]
        if req.get("tone"):
            c.tone = req["tone"]
    return chars


class JobProgress(Progress):
    """Progression écrite dans la base, lisible par l'appli pendant la génération."""

    def __init__(self, db: Database, job_id: str):
        super().__init__(quiet=True)
        self.db, self.job_id = db, job_id

    def _emit(self, msg: str) -> None:
        self.db.append_progress(self.job_id, msg)


class Worker:
    def __init__(self, db: Database, storage: Storage, settings: Settings, *, mock: bool,
                 work_dir: Path, workers: int = 1, poll_interval: float = 1.0):
        self.db, self.storage, self.settings, self.mock = db, storage, settings, mock
        self.work_dir = Path(work_dir)
        self.n_workers = workers
        self.poll_interval = poll_interval
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        requeued = self.db.requeue_interrupted()
        if requeued:
            log.warning("%d tâche(s) interrompue(s) remise(s) en file", requeued)
        for i in range(self.n_workers):
            t = threading.Thread(target=self._loop, name=f"worker-{i}", daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout)

    def _loop(self) -> None:
        while not self._stop.is_set():
            if not self.run_once():
                self._stop.wait(self.poll_interval)

    def run_once(self) -> bool:
        """Traite une tâche si possible. Renvoie False si la file est vide."""
        job = self.db.claim_next_job()
        if not job:
            return False
        self.process(job)
        return True

    def process(self, job: dict) -> None:
        jid = job["id"]
        work = self.work_dir / jid
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        settings = copy.copy(self.settings)
        settings.output_dir = work / "out"
        progress = JobProgress(self.db, jid)
        try:
            providers = build_providers(settings, mock=self.mock)
            if job["kind"] == "generate":
                out_dir = self._generate(job, settings, providers, progress)
            else:
                out_dir = self._revoice(job, work, settings, providers, progress)
            report = json.loads((out_dir / "report.json").read_text(encoding="utf-8"))
            spent = report["cost"]["totals"]["today"]["cost_usd"]
            charged = job["reserved_credits"]  # prix fixe en jetons ; le coût réel est suivi à part
            eid = "ep_" + uuid.uuid4().hex[:16]
            self.storage.put_episode(eid, out_dir)
            self.db.finish_job(jid, status="done", cost_usd=spent, charged=charged,
                               episode=episode_from_report(eid, report, job["request"]))
            progress.done(f"Épisode prêt ({eid})")
        except SubjectRefused as exc:
            self.db.finish_job(jid, status="refused", cost_usd=None, charged=0, error=str(exc))
        except (CharacterError, ValueError) as exc:
            self.db.finish_job(jid, status="failed", cost_usd=None, charged=0,
                               error=redact(f"Paramètres invalides : {exc}", settings))
        except SceneSynthesisError as exc:
            # Les scènes réussies sont en cache : relancer la même demande ne refait que les autres.
            self.db.finish_job(jid, status="failed", cost_usd=None, charged=0,
                               error="Synthèse vocale en échec pour : " + ", ".join(exc.failed)
                               + ". Relancez la demande : seules ces scènes seront refaites.")
        except Exception as exc:  # noqa: BLE001
            log.exception("tâche %s en échec", jid)
            self.db.finish_job(jid, status="failed", cost_usd=None, charged=0,
                               error=redact(f"{type(exc).__name__}: {exc}", settings))
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def _generate(self, job, settings, providers, progress) -> Path:
        from podcast_engine.pipeline.orchestrator import generate

        req = job["request"]
        params = EpisodeParams(subject=req["subject"], duration_min=req["duration_min"], level=req["level"],
                               format=req["format"], characters=build_characters(req),
                               voice_quality=req.get("voice_quality") or settings.default_voice_quality)
        return generate(params, providers, settings, progress)

    def _revoice(self, job, work, settings, providers, progress) -> Path:
        from podcast_engine.pipeline.orchestrator import revoice

        req = job["request"]
        src = self.storage.local_path(job["source_episode_id"])
        copy_dir = work / "source"
        shutil.copytree(src, copy_dir)
        params = json.loads((copy_dir / "params.json").read_text(encoding="utf-8"))
        current = [Character.from_dict(c) for c in params["characters"]]
        chars = apply_revoice(current, req.get("characters") or [])
        for c in chars:
            if req.get("pace"):
                c.pace = req["pace"]
            if req.get("tone"):
                c.tone = req["tone"]
        return revoice(copy_dir, chars, providers, settings, progress,
                       voice_quality=req.get("voice_quality"))
