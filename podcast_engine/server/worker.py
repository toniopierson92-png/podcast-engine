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
from podcast_engine.providers.factory import build_providers
from podcast_engine.server.db import Database
from podcast_engine.server.storage import Storage

log = logging.getLogger(__name__)


def credits_cfg() -> dict:
    return load_toml("server.toml")["credits"]


def usd_to_credits(usd: float) -> int:
    return max(0, math.ceil(round(usd / credits_cfg()["credit_value_usd"], 6)))


def estimate_credits(kind: str, duration_min: int, voice_quality: str) -> int:
    cfg = credits_cfg()
    table = cfg["estimate_usd_per_minute"] if kind == "generate" else cfg["revoice_usd_per_minute"]
    return usd_to_credits(table.get(voice_quality, max(table.values())) * duration_min)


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
            charged = min(usd_to_credits(spent), job["reserved_credits"])
            eid = "ep_" + uuid.uuid4().hex[:16]
            self.storage.put_episode(eid, out_dir)
            self.db.finish_job(jid, status="done", cost_usd=spent, charged=charged,
                               episode={"id": eid, "title": report.get("title") or "",
                                        "duration_s": report["duration"]["actual_s"]})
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
