"""API HTTP du moteur de podcasts (FastAPI).

Authentification : en-tête « Authorization: Bearer <jeton> ». Le jeton administrateur
(PODCAST_ADMIN_TOKEN) permet de créer des utilisateurs et de leur attribuer des crédits.
La clé Gemini reste sur le serveur et n'est jamais renvoyée.
"""

from __future__ import annotations

import hmac
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from podcast_engine.characters import CharacterError, voice_catalog
from podcast_engine.config import Settings, load_toml
from podcast_engine.models import DURATIONS, FORMATS, LEVELS, PACES, TONES, VOICE_QUALITIES
from podcast_engine.pipeline.planner import SubjectRefused, local_screen
from podcast_engine.server.db import Database, InsufficientCredits
from podcast_engine.server.storage import LocalStorage, Storage
from podcast_engine.server.worker import Worker, build_characters, estimate_credits

Pace = Literal[PACES]  # type: ignore[valid-type]
Tone = Literal[TONES]  # type: ignore[valid-type]
Quality = Literal[VOICE_QUALITIES]  # type: ignore[valid-type]


class CharacterIn(BaseModel):
    name: str | None = Field(None, max_length=40)
    role: str | None = None
    voice: str | None = None
    tone: Tone | None = None
    pace: Pace | None = None


class EpisodeRequest(BaseModel):
    subject: str = Field(..., min_length=3, max_length=300)
    duration_min: Literal[DURATIONS] = 5  # type: ignore[valid-type]
    level: Literal[LEVELS] = "debutant"  # type: ignore[valid-type]
    format: Literal[FORMATS] = "duo_complice"  # type: ignore[valid-type]
    characters: list[CharacterIn] | None = Field(None, max_length=3)
    pace: Pace | None = None
    tone: Tone | None = None
    voice_quality: Quality | None = None


class RevoiceRequest(BaseModel):
    characters: list[CharacterIn] | None = Field(None, max_length=3)
    pace: Pace | None = None
    tone: Tone | None = None
    voice_quality: Quality | None = None


class NewUser(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    credits: int | None = Field(None, ge=0)


class CreditChange(BaseModel):
    delta: int
    reason: str = Field("ajustement manuel", max_length=200)


def _job_view(db: Database, job: dict) -> dict:
    view = {
        "id": job["id"],
        "kind": job["kind"],
        "status": job["status"],
        "request": job["request"],
        "progress": job["progress"],
        "queue_position": db.queue_position(job["id"]),
        "reserved_credits": job["reserved_credits"],
        "charged_credits": job["charged_credits"],
        "cost_usd": job["cost_usd"],
        "error": job["error"],
        "episode_id": job["episode_id"],
        "source_episode_id": job["source_episode_id"],
        "created_at": job["created_at"],
        "started_at": job["started_at"],
        "finished_at": job["finished_at"],
    }
    if job["episode_id"]:
        base = f"/v1/episodes/{job['episode_id']}"
        view["links"] = {"episode": base, "audio": base + "/audio", "transcript": base + "/transcript",
                         "sources": base + "/sources"}
    return view


def create_app(settings: Settings, *, data_dir: Path, mock: bool = False, admin_token: str | None = None,
               start_worker: bool = True, storage: Storage | None = None,
               workers: int | None = None) -> FastAPI:
    data_dir = Path(data_dir)
    settings.cache_dir = data_dir / "cache"
    db = Database(data_dir / "podcast.db")
    storage = storage or LocalStorage(data_dir / "episodes")
    worker = Worker(db, storage, settings, mock=mock, work_dir=data_dir / "work",
                    workers=workers or load_toml("server.toml")["queue"]["workers"])
    admin_token = admin_token or os.environ.get("PODCAST_ADMIN_TOKEN") or None

    @asynccontextmanager
    async def lifespan(_app):
        if start_worker:
            worker.start()
        yield
        if start_worker:
            worker.stop()

    app = FastAPI(title="Podcast IA", version="0.2.0", lifespan=lifespan)
    app.state.db, app.state.storage, app.state.worker = db, storage, worker

    def bearer(authorization: str | None = Header(None)) -> str:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Jeton d'accès manquant.")
        return authorization.split(" ", 1)[1].strip()

    def current_user(token: str = Depends(bearer)) -> dict:
        user = db.user_by_token(token)
        if not user:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Jeton d'accès invalide.")
        return user

    def require_admin(token: str = Depends(bearer)) -> None:
        if not admin_token or not hmac.compare_digest(token, admin_token):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé à l'administrateur.")

    def own_job(jid: str, user: dict) -> dict:
        job = db.get_job(jid)
        if not job or job["user_id"] != user["id"]:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Tâche introuvable.")
        return job

    def own_episode(eid: str, user: dict) -> dict:
        ep = db.get_episode(eid)
        if not ep or ep["user_id"] != user["id"] or not storage.exists(eid):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Épisode introuvable.")
        return ep

    def submit(user: dict, kind: str, request: dict, duration: int, quality: str,
               source: str | None = None) -> dict:
        reserve = estimate_credits(kind, duration, quality)
        try:
            job = db.create_job(user["id"], kind, request, reserve, source_episode_id=source)
        except InsufficientCredits:
            raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED,
                                f"Crédits insuffisants : {reserve} nécessaires, {user['credits']} disponibles.")
        return _job_view(db, job)

    # --- Public ---------------------------------------------------------------------

    @app.get("/health")
    def health():
        return {"status": "ok", "mock": mock}

    @app.get("/v1/voices")
    def voices():
        return list(voice_catalog().values())

    @app.get("/v1/formats")
    def formats():
        return [{"id": k, "label": p["label"], "description": p["writing"], "characters": p["characters"]}
                for k, p in load_toml("presets.toml").items()]

    # --- Utilisateur ----------------------------------------------------------------

    @app.get("/v1/me")
    def me(user: dict = Depends(current_user)):
        return {**user, "ledger": db.ledger(user["id"], 20)}

    @app.post("/v1/episodes", status_code=status.HTTP_202_ACCEPTED)
    def create_episode(body: EpisodeRequest, user: dict = Depends(current_user)):
        req = body.model_dump()
        req["subject"] = req["subject"].strip()
        if req["characters"]:
            req["characters"] = [{k: v for k, v in c.items() if v is not None} for c in req["characters"]]
        try:
            local_screen(req["subject"])
            build_characters(req)  # validation immédiate (voix, rôles, présentateur...)
        except SubjectRefused as exc:
            raise HTTPException(422, f"Sujet refusé : {exc}")
        except CharacterError as exc:
            raise HTTPException(422, f"Personnages invalides : {exc}")
        quality = req["voice_quality"] or settings.default_voice_quality
        return submit(user, "generate", req, req["duration_min"], quality)

    @app.get("/v1/jobs")
    def list_jobs(user: dict = Depends(current_user)):
        return [_job_view(db, j) for j in db.list_jobs(user["id"])]

    @app.get("/v1/jobs/{jid}")
    def get_job(jid: str, user: dict = Depends(current_user)):
        return _job_view(db, own_job(jid, user))

    @app.delete("/v1/jobs/{jid}")
    def cancel_job(jid: str, user: dict = Depends(current_user)):
        own_job(jid, user)
        if not db.cancel_job(jid):
            raise HTTPException(status.HTTP_409_CONFLICT, "Seule une tâche en attente peut être annulée.")
        return _job_view(db, db.get_job(jid))

    @app.get("/v1/episodes")
    def list_episodes(user: dict = Depends(current_user)):
        return db.list_episodes(user["id"])

    @app.get("/v1/episodes/{eid}")
    def get_episode(eid: str, user: dict = Depends(current_user)):
        ep = own_episode(eid, user)
        report = json.loads(storage.local_path(eid, "report.json").read_text(encoding="utf-8"))
        return {**ep, "params": report.get("params"), "duration": report.get("duration"),
                "scenes": report.get("scenes"), "verification": report.get("verification"),
                "ai_label": report.get("audio", {}).get("ai_label")}

    @app.get("/v1/episodes/{eid}/audio")
    def get_audio(eid: str, user: dict = Depends(current_user)):
        own_episode(eid, user)
        return FileResponse(storage.local_path(eid, "episode.mp3"), media_type="audio/mpeg",
                            filename=f"{eid}.mp3")

    @app.get("/v1/episodes/{eid}/transcript")
    def get_transcript(eid: str, user: dict = Depends(current_user)):
        own_episode(eid, user)
        return FileResponse(storage.local_path(eid, "transcript.md"), media_type="text/markdown; charset=utf-8")

    @app.get("/v1/episodes/{eid}/sources")
    def get_sources(eid: str, user: dict = Depends(current_user)):
        own_episode(eid, user)
        return json.loads(storage.local_path(eid, "sources.json").read_text(encoding="utf-8"))

    @app.post("/v1/episodes/{eid}/revoice", status_code=status.HTTP_202_ACCEPTED)
    def revoice_episode(eid: str, body: RevoiceRequest, user: dict = Depends(current_user)):
        ep = own_episode(eid, user)
        req = body.model_dump()
        if req["characters"]:
            req["characters"] = [{k: v for k, v in c.items() if v is not None} for c in req["characters"]]
        params = json.loads(storage.local_path(eid, "params.json").read_text(encoding="utf-8"))
        quality = req["voice_quality"] or params.get("voice_quality") or settings.default_voice_quality
        minutes = max(1, round((ep.get("duration_s") or params["duration_min"] * 60) / 60))
        return submit(user, "revoice", req, minutes, quality, source=eid)

    # --- Administration ---------------------------------------------------------------

    @app.post("/v1/admin/users", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_admin)])
    def admin_create_user(body: NewUser):
        credits = body.credits if body.credits is not None else load_toml("server.toml")["credits"]["initial_credits"]
        user, token = db.create_user(body.name, credits)
        return {**user, "token": token, "note": "Conservez ce jeton : il ne sera plus affiché."}

    @app.post("/v1/admin/users/{uid}/credits", dependencies=[Depends(require_admin)])
    def admin_credits(uid: str, body: CreditChange):
        try:
            return db.add_credits(uid, body.delta, body.reason)
        except KeyError:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Utilisateur introuvable.")

    return app
