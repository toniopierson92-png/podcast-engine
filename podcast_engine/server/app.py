"""API HTTP du moteur de podcasts (FastAPI).

Authentification : en-tête « Authorization: Bearer <jeton> ». Le jeton administrateur
(PODCAST_ADMIN_TOKEN) permet de créer des utilisateurs, de gérer crédits et formules, et
de modérer. La clé Gemini reste sur le serveur et n'est jamais renvoyée.
"""

from __future__ import annotations

import hmac
import logging
import json
import os
import random
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from podcast_engine.characters import CharacterError, voice_catalog
from podcast_engine.config import Settings, load_toml
from podcast_engine.models import DURATIONS, FORMATS, LEVELS, PACES, TONES, VOICE_QUALITIES
from podcast_engine.pipeline.planner import SubjectRefused, category_ids, classify_subject, local_screen
from podcast_engine.server.db import Database, InsufficientCredits
from podcast_engine.server.samples import sample_path
from podcast_engine.server.storage import LocalStorage, Storage
from podcast_engine.server.worker import Worker, build_characters, estimate
from podcast_engine.text_utils import normalize_subject, topic_words

Pace = Literal[PACES]  # type: ignore[valid-type]
Tone = Literal[TONES]  # type: ignore[valid-type]
Quality = Literal[VOICE_QUALITIES]  # type: ignore[valid-type]
Duration = Literal[DURATIONS]  # type: ignore[valid-type]
Format = Literal[FORMATS]  # type: ignore[valid-type]
log = logging.getLogger(__name__)
AI_LABEL = "Contenu généré par intelligence artificielle"


class CharacterIn(BaseModel):
    name: str | None = Field(None, max_length=40)
    role: str | None = None
    voice: str | None = None
    tone: Tone | None = None
    pace: Pace | None = None


class EpisodeRequest(BaseModel):
    subject: str = Field(..., min_length=3, max_length=300)
    duration_min: Duration = 5
    level: Literal[LEVELS] = "debutant"  # type: ignore[valid-type]
    format: Format = "interview_expert"
    characters: list[CharacterIn] | None = Field(None, max_length=3)
    pace: Pace | None = None
    tone: Tone | None = None
    voice_quality: Quality | None = None
    private: bool = False  # interrupteur « Garder privé » ; publié dans le feed par défaut
    # « Créer ma version » : créer même si un épisode existant traite déjà le sujet.
    force: bool = False


class EstimateRequest(BaseModel):
    duration_min: Duration = 5
    voice_quality: Quality | None = None


class RevoiceRequest(BaseModel):
    characters: list[CharacterIn] | None = Field(None, max_length=3)
    pace: Pace | None = None
    tone: Tone | None = None
    voice_quality: Quality | None = None


class ClassifyRequest(BaseModel):
    subject: str = Field(..., min_length=3, max_length=300)


class VisibilityChange(BaseModel):
    public: bool


class Progress(BaseModel):
    position_s: float = Field(..., ge=0)
    completed: bool = False


class ProfileIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=40)


class PlaylistIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)


class ReportIn(BaseModel):
    reason: str = Field(..., min_length=2, max_length=300)


class NewUser(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    tokens: int | None = Field(None, ge=0)
    plan: str | None = None


class TokenChange(BaseModel):
    delta: int
    reason: str = Field("ajustement manuel", max_length=200)


class PlanChange(BaseModel):
    plan: str


class FeedbackIn(BaseModel):
    screen: str = Field(..., min_length=1, max_length=40)
    text: str = Field(..., min_length=1, max_length=2000)
    episode_id: str | None = Field(None, max_length=40)
    position_s: float | None = Field(None, ge=0)


class Moderation(BaseModel):
    action: Literal["restore", "remove"]


def server_cfg() -> dict:
    return load_toml("server.toml")


def categories() -> list[dict]:
    return load_toml("categories.toml")["categories"]


def _job_view(db: Database, job: dict) -> dict:
    view = {k: job[k] for k in ("id", "kind", "status", "request", "progress", "error", "episode_id",
                                "source_episode_id", "created_at", "started_at", "finished_at")}
    view["tokens"] = job["reserved_credits"]
    view["charged_tokens"] = job["charged_credits"]
    view["queue_position"] = db.queue_position(job["id"])
    if job["episode_id"]:
        view["links"] = _links(job["episode_id"])
    return view


def _links(eid: str) -> dict:
    base = f"/v1/episodes/{eid}"
    return {"episode": base, "audio": base + "/audio", "transcript": base + "/transcript",
            "sources": base + "/sources"}


def _card(row: dict) -> dict:
    """Une carte d'épisode pour le feed, la recherche et la bibliothèque."""
    return {
        "id": row["id"], "title": row["title"], "keyword": row["keyword"], "category": row["category"],
        "subject": row["subject"], "format": row["format"], "level": row["level"],
        "duration_min": row["duration_min"], "duration_s": row["duration_s"],
        "author": {"id": row["user_id"], "name": row["author_name"]},
        "listens": row["listens"], "saved": bool(row["saved"]), "position_s": row["position_s"],
        "is_public": bool(row["is_public"]), "status": row["status"], "created_at": row["created_at"],
        "ai_label": AI_LABEL, "links": _links(row["id"]),
    }


def create_app(settings: Settings, *, data_dir: Path, mock: bool = False, admin_token: str | None = None,
               start_worker: bool = True, storage: Storage | None = None,
               workers: int | None = None) -> FastAPI:
    data_dir = Path(data_dir)
    settings.cache_dir = data_dir / "cache"
    db = Database(data_dir / "podcast.db")
    storage = storage or LocalStorage(data_dir / "episodes")
    samples_dir = data_dir / "voice_samples"
    worker = Worker(db, storage, settings, mock=mock, work_dir=data_dir / "work",
                    workers=workers or server_cfg()["queue"]["workers"])
    admin_token = admin_token or os.environ.get("PODCAST_ADMIN_TOKEN") or None
    plans = server_cfg()["plans"]

    @asynccontextmanager
    async def lifespan(_app):
        if start_worker:
            worker.start()
        yield
        if start_worker:
            worker.stop()

    app = FastAPI(title="Ombrevoix API", version="0.3.0", lifespan=lifespan)
    app.state.db, app.state.storage, app.state.worker = db, storage, worker
    # Aperçu de l'appli dans un navigateur (bêta) : origines autorisées, séparées par des virgules.
    origins = [o.strip() for o in os.environ.get("PODCAST_CORS_ORIGINS", "").split(",") if o.strip()]
    if origins:
        from fastapi.middleware.cors import CORSMiddleware

        app.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])

    @lru_cache(maxsize=1)
    def llm():
        from podcast_engine.providers.factory import build_providers

        return build_providers(settings, mock=mock).llm

    @lru_cache(maxsize=2048)
    def classify_cached(norm: str, subject: str) -> dict:
        return classify_subject(llm(), subject, settings.models["plan"])

    # --- Authentification -------------------------------------------------------------

    def bearer(authorization: str | None = Header(None)) -> str:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Jeton d'accès manquant.")
        return authorization.split(" ", 1)[1].strip()

    def plan_of(user: dict) -> dict:
        return plans.get(user.get("plan")) or plans[server_cfg()["default"]["plan"]]

    def current_user(token: str = Depends(bearer)) -> dict:
        user = db.user_by_token(token)
        if not user:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Jeton d'accès invalide.")
        return db.refresh_monthly(user["id"], plan_of(user)["monthly_tokens"])

    def wallet(user: dict) -> dict:
        """Jetons de l'utilisateur, tels qu'affichés dans l'appli."""
        y, m = map(int, user["tokens_month"].split("-")) if user["tokens_month"] else (0, 0)
        renews = f"{y + m // 12:04d}-{m % 12 + 1:02d}-01" if y else None
        return {"total": user["monthly_tokens"] + user["credits"], "monthly": user["monthly_tokens"],
                "extra": user["credits"], "monthly_allowance": plan_of(user)["monthly_tokens"],
                "renews_on": renews, "minutes_per_token": server_cfg()["tokens"]["minutes_per_token"]}

    def public_user(user: dict) -> dict:
        return {"id": user["id"], "name": user["name"], "plan": user["plan"], "created_at": user["created_at"],
                "tokens": wallet(user)}

    def similar_to(subject: str, user: dict, info: dict | None) -> list[dict]:
        """Épisodes publics existants sur le même sujet (proposés avant de créer)."""
        cfg = server_cfg()["similar"]
        words = topic_words(subject)
        if info:
            words |= topic_words(" ".join(info.get("concepts", [])))
        rows = db.similar(user["id"], words, min_score=cfg["min_score"], limit=cfg["limit"],
                          max_age_s=cfg["max_age_days"] * 86400, news_max_age_s=cfg["news_max_age_days"] * 86400,
                          query_is_news=bool(info and info.get("news")))
        return [{**_card(r), "score": r["score"]} for r in rows]

    def classify_safe(subject: str) -> dict | None:
        try:
            return classify_cached(normalize_subject(subject), subject.strip())
        except Exception:  # noqa: BLE001 — la détection est un confort : jamais bloquante
            log.warning("Classement du sujet indisponible.")
            return None

    def require_admin(token: str = Depends(bearer)) -> None:
        if not admin_token or not hmac.compare_digest(token, admin_token):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé à l'administrateur.")

    def own_job(jid: str, user: dict) -> dict:
        job = db.get_job(jid)
        if not job or job["user_id"] != user["id"]:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Tâche introuvable.")
        return job

    def visible_episode(eid: str, user: dict) -> dict:
        row = db.episode_for(eid, user["id"])
        if not row or row["status"] == "removed" or not storage.exists(eid):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Épisode introuvable.")
        return row

    def own_episode(eid: str, user: dict) -> dict:
        row = visible_episode(eid, user)
        if row["user_id"] != user["id"]:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Seul l'auteur peut faire cela.")
        return row

    def check_plan(user: dict, duration: int, quality: str) -> None:
        plan = plan_of(user)
        if duration > plan["max_duration_min"]:
            best = next((k for k, p in plans.items() if p["max_duration_min"] >= duration), None)
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                f"La durée de {duration} min demande la formule « {plans[best]['label']} »."
                                if best else "Durée non disponible.")
        if quality == "premium" and not plan.get("premium_voice"):
            best = next((p["label"] for p in plans.values() if p.get("premium_voice")), "Premium")
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"La voix premium demande la formule « {best} ».")

    def submit(user: dict, kind: str, request: dict, duration: int, quality: str,
               source: str | None = None) -> dict:
        est = estimate(kind, duration, quality)
        try:
            job = db.create_job(user["id"], kind, request, est["tokens"], source_episode_id=source)
        except InsufficientCredits:
            have = user["monthly_tokens"] + user["credits"]
            raise HTTPException(status.HTTP_402_PAYMENT_REQUIRED,
                                f"Jetons insuffisants : {est['tokens']} nécessaire(s), {have} disponible(s).")
        return _job_view(db, job)

    def clean_characters(req: dict) -> dict:
        if req.get("characters"):
            req["characters"] = [{k: v for k, v in c.items() if v is not None} for c in req["characters"]]
        return req

    # --- Public -------------------------------------------------------------------------

    @app.get("/health")
    def health():
        return {"status": "ok", "mock": mock}

    @app.get("/v1/voices")
    def voices():
        out = []
        for v in voice_catalog().values():
            has = sample_path(samples_dir, v["name"], "standard").exists()
            out.append({**v, "sample": f"/v1/voices/{v['name']}/sample" if has else None})
        return out

    @app.get("/v1/voices/{name}/sample")
    def voice_sample(name: str, quality: Quality = "standard"):
        if name.lower() not in voice_catalog():
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Voix inconnue.")
        path = sample_path(samples_dir, voice_catalog()[name.lower()]["name"], quality)
        if not path.exists():
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Extrait pas encore généré.")
        return FileResponse(path, media_type="audio/mpeg")

    @app.get("/v1/formats")
    def formats():
        return [{"id": k, "label": p["label"], "description": p["writing"], "characters": p["characters"],
                 "voices": len(p["characters"])} for k, p in load_toml("presets.toml").items()]

    @app.get("/v1/plans")
    def list_plans():
        return [{"id": k, **p} for k, p in plans.items()]

    @app.get("/v1/topup")
    def topup():
        """Recharge de jetons proposée quand il n'en reste plus (achat intégré)."""
        return server_cfg()["topup"]

    @app.get("/v1/categories")
    def list_categories():
        counts = db.category_counts()
        return [{**c, "episodes": counts.get(c["id"], 0)} for c in categories()]

    # --- Création -----------------------------------------------------------------------

    @app.get("/v1/me")
    def me(user: dict = Depends(current_user)):
        created = len(db.my_episodes(user["id"], 10_000, 0))
        return {**public_user(user), "plan_details": plan_of(user), "episodes_created": created,
                "listening_seconds": round(db.listening_seconds(user["id"])), "ledger": db.ledger(user["id"], 20)}

    @app.patch("/v1/me")
    def update_me(body: ProfileIn, user: dict = Depends(current_user)):
        name = body.name.strip()
        if not name:
            raise HTTPException(422, "Ton nom ne peut pas être vide.")
        db.rename_user(user["id"], name)
        return me(db.get_user(user["id"]))

    @app.delete("/v1/me", status_code=status.HTTP_204_NO_CONTENT)
    def delete_me(user: dict = Depends(current_user)):
        db.delete_user(user["id"])

    @app.post("/v1/estimate")
    def estimate_cost(body: EstimateRequest, user: dict = Depends(current_user)):
        quality = body.voice_quality or settings.default_voice_quality
        tokens = estimate("generate", body.duration_min, quality)["tokens"]
        plan = plan_of(user)
        return {"tokens": tokens,
                "allowed_by_plan": body.duration_min <= plan["max_duration_min"]
                and (quality != "premium" or plan.get("premium_voice", False)),
                "enough_tokens": wallet(user)["total"] >= tokens, "wallet": wallet(user)}

    @app.post("/v1/classify")
    def classify(body: ClassifyRequest, user: dict = Depends(current_user)):
        """Catégorie détectée pendant la saisie du sujet (appel très court, mis en cache)."""
        try:
            local_screen(body.subject)
        except SubjectRefused as exc:
            raise HTTPException(422, f"Sujet refusé : {exc}")
        info = classify_cached(normalize_subject(body.subject), body.subject.strip())
        # L'appli affiche « Déjà disponible » : écouter ne coûte aucun jeton.
        return {**info, "similar": similar_to(body.subject, user, info)}

    @app.get("/v1/similar")
    def similar(subject: str = Query(..., min_length=3, max_length=300), user: dict = Depends(current_user)):
        return similar_to(subject, user, classify_safe(subject))

    @app.get("/v1/suggestions")
    def suggestions(category: str | None = None, n: int = Query(3, ge=1, le=10)):
        """Idées pour le bouton « Surprends-moi »."""
        ideas = load_toml("suggestions.toml")["ideas"]
        pool = ideas.get(category, []) if category else [i for v in ideas.values() for i in v]
        return random.sample(pool, min(n, len(pool)))

    @app.post("/v1/episodes", status_code=status.HTTP_202_ACCEPTED)
    def create_episode(body: EpisodeRequest, user: dict = Depends(current_user)):
        req = clean_characters(body.model_dump())
        req["subject"] = req["subject"].strip()
        try:
            local_screen(req["subject"])
            build_characters(req)  # validation immédiate (voix, rôles, présentateur...)
        except SubjectRefused as exc:
            raise HTTPException(422, f"Sujet refusé : {exc}")
        except CharacterError as exc:
            raise HTTPException(422, f"Personnages invalides : {exc}")
        quality = req["voice_quality"] or settings.default_voice_quality
        check_plan(user, req["duration_min"], quality)
        info = classify_safe(req["subject"])
        if not req.pop("force"):
            found = similar_to(req["subject"], user, info)
            if found:
                # Le sujet existe déjà : l'appli le propose, l'utilisateur peut quand même créer
                # sa version en renvoyant la demande avec force = true. Aucun jeton n'est pris.
                return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={
                    "detail": "Ce sujet a déjà été traité : vous pouvez l'écouter sans utiliser de jeton.",
                    "similar": found})
        req["concepts"] = (info or {}).get("concepts", [])
        req["news"] = bool((info or {}).get("news"))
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

    # --- Feed, recherche, bibliothèque ---------------------------------------------------

    @app.get("/v1/feed")
    def feed(tab: Literal["feed", "abonnements", "nouveautes"] = "feed", category: str | None = None,
             limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0),
             user: dict = Depends(current_user)):
        return [_card(r) for r in db.feed(user["id"], tab, category, limit, offset)]

    @app.get("/v1/search")
    def search(q: str = Query("", max_length=200), category: str | None = None,
               limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0),
               user: dict = Depends(current_user)):
        if category and category not in category_ids():
            raise HTTPException(422, "Catégorie inconnue.")
        rows = db.search(user["id"], normalize_subject(q), category, limit, offset)
        # Si personne n'a encore traité le sujet, l'appli propose « Générer ».
        return {"results": [_card(r) for r in rows], "can_generate": bool(q.strip()) and not rows and offset == 0}

    @app.get("/v1/library")
    def library(tab: Literal["creations", "enregistres"] = "creations",
                limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0),
                user: dict = Depends(current_user)):
        rows = (db.my_episodes(user["id"], limit, offset) if tab == "creations"
                else db.saved_episodes(user["id"], limit, offset))
        pending = [_job_view(db, j) for j in db.list_jobs(user["id"], 20)
                   if j["status"] in ("queued", "running")] if tab == "creations" and offset == 0 else []
        return {"pending": pending, "episodes": [_card(r) for r in rows]}

    # --- Playlists ----------------------------------------------------------------------

    def own_playlist(pid: str, user: dict) -> dict:
        pl = db.get_playlist(pid, user["id"])
        if not pl:
            raise HTTPException(404, "Playlist introuvable.")
        return pl

    def _playlist_view(row: dict) -> dict:
        return {"id": row["id"], "name": row["name"], "count": row.get("count", 0),
                "category": row.get("category"), "keyword": row.get("keyword"),
                "contains": bool(row.get("contains")), "created_at": row["created_at"]}

    @app.get("/v1/playlists")
    def list_playlists(episode_id: str | None = None, user: dict = Depends(current_user)):
        """Mes playlists ; avec episode_id, chacune dit si l'épisode y est déjà (feuille « Ajouter à »)."""
        return [_playlist_view(r) for r in db.playlists(user["id"], episode_id)]

    @app.post("/v1/playlists", status_code=status.HTTP_201_CREATED)
    def create_playlist(body: PlaylistIn, user: dict = Depends(current_user)):
        name = body.name.strip()
        if not name:
            raise HTTPException(422, "Donne un nom à la playlist.")
        return _playlist_view(db.create_playlist(user["id"], name))

    @app.get("/v1/playlists/{pid}")
    def get_playlist(pid: str, limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
                     user: dict = Depends(current_user)):
        pl = own_playlist(pid, user)
        rows = db.playlist_episodes(pid, user["id"], limit, offset)
        return {**_playlist_view({**pl, "count": len(rows)}), "episodes": [_card(r) for r in rows]}

    @app.patch("/v1/playlists/{pid}")
    def rename_playlist(pid: str, body: PlaylistIn, user: dict = Depends(current_user)):
        own_playlist(pid, user)
        db.rename_playlist(pid, user["id"], body.name.strip())
        return _playlist_view(db.get_playlist(pid, user["id"]))

    @app.delete("/v1/playlists/{pid}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_playlist(pid: str, user: dict = Depends(current_user)):
        own_playlist(pid, user)
        db.delete_playlist(pid, user["id"])

    @app.put("/v1/playlists/{pid}/episodes/{eid}", status_code=status.HTTP_204_NO_CONTENT)
    def playlist_add(pid: str, eid: str, user: dict = Depends(current_user)):
        own_playlist(pid, user)
        visible_episode(eid, user)
        db.playlist_add(pid, eid, True)

    @app.delete("/v1/playlists/{pid}/episodes/{eid}", status_code=status.HTTP_204_NO_CONTENT)
    def playlist_remove(pid: str, eid: str, user: dict = Depends(current_user)):
        own_playlist(pid, user)
        db.playlist_add(pid, eid, False)

    # --- Épisode ------------------------------------------------------------------------

    @app.get("/v1/episodes/{eid}")
    def get_episode(eid: str, user: dict = Depends(current_user)):
        row = visible_episode(eid, user)
        report = json.loads(storage.local_path(eid, "report.json").read_text(encoding="utf-8"))
        return {**_card(row), "characters": report.get("params", {}).get("characters"),
                "chapters": report.get("chapters", []), "duration": report.get("duration"),
                "verification": {k: v for k, v in (report.get("verification") or {}).items() if k != "details"}}

    @app.get("/v1/episodes/{eid}/audio")
    def get_audio(eid: str, user: dict = Depends(current_user)):
        visible_episode(eid, user)
        return FileResponse(storage.local_path(eid, "episode.mp3"), media_type="audio/mpeg",
                            filename=f"{eid}.mp3")

    @app.get("/v1/episodes/{eid}/transcript")
    def get_transcript(eid: str, user: dict = Depends(current_user)):
        visible_episode(eid, user)
        return FileResponse(storage.local_path(eid, "transcript.md"), media_type="text/markdown; charset=utf-8")

    @app.get("/v1/episodes/{eid}/sources")
    def get_sources(eid: str, user: dict = Depends(current_user)):
        visible_episode(eid, user)
        data = json.loads(storage.local_path(eid, "sources.json").read_text(encoding="utf-8"))
        dossier = data.get("dossier", {})
        return {"sources": dossier.get("sources", []), "summary": dossier.get("summary"),
                "quality": dossier.get("quality")}

    @app.patch("/v1/episodes/{eid}")
    def set_visibility(eid: str, body: VisibilityChange, user: dict = Depends(current_user)):
        own_episode(eid, user)
        db.set_public(eid, user["id"], body.public)
        return _card(db.episode_for(eid, user["id"]))

    @app.delete("/v1/episodes/{eid}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_episode(eid: str, user: dict = Depends(current_user)):
        own_episode(eid, user)
        db.delete_episode(eid, user["id"])

    @app.put("/v1/episodes/{eid}/save", status_code=status.HTTP_204_NO_CONTENT)
    def save(eid: str, user: dict = Depends(current_user)):
        visible_episode(eid, user)
        db.save(user["id"], eid, True)

    @app.delete("/v1/episodes/{eid}/save", status_code=status.HTTP_204_NO_CONTENT)
    def unsave(eid: str, user: dict = Depends(current_user)):
        db.save(user["id"], eid, False)

    @app.put("/v1/episodes/{eid}/progress", status_code=status.HTTP_204_NO_CONTENT)
    def progress(eid: str, body: Progress, user: dict = Depends(current_user)):
        visible_episode(eid, user)
        db.record_progress(user["id"], eid, body.position_s, body.completed)

    @app.post("/v1/episodes/{eid}/report", status_code=status.HTTP_202_ACCEPTED)
    def report_episode(eid: str, body: ReportIn, user: dict = Depends(current_user)):
        row = visible_episode(eid, user)
        if row["user_id"] == user["id"]:
            raise HTTPException(status.HTTP_409_CONFLICT, "Impossible de signaler son propre épisode.")
        hidden = db.report(eid, user["id"], body.reason, server_cfg()["moderation"]["hide_after_reports"])
        return {"reported": True, "hidden": hidden}

    @app.post("/v1/episodes/{eid}/revoice", status_code=status.HTTP_202_ACCEPTED)
    def revoice_episode(eid: str, body: RevoiceRequest, user: dict = Depends(current_user)):
        row = own_episode(eid, user)
        req = clean_characters(body.model_dump())
        params = json.loads(storage.local_path(eid, "params.json").read_text(encoding="utf-8"))
        quality = req["voice_quality"] or params.get("voice_quality") or settings.default_voice_quality
        minutes = max(1, round((row.get("duration_s") or params["duration_min"] * 60) / 60))
        req["private"] = not row["is_public"]
        req["concepts"] = row["search_text"].split()
        req["news"] = row["topic_type"] == "actualite"
        return submit(user, "revoice", req, minutes, quality, source=eid)

    # --- Créateurs ----------------------------------------------------------------------

    @app.get("/v1/users/{uid}")
    def profile(uid: str, user: dict = Depends(current_user)):
        prof = db.public_profile(uid, user["id"])
        if not prof:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Utilisateur introuvable.")
        return prof

    def _other(uid: str, user: dict) -> None:
        if uid == user["id"] or not db.get_user(uid):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Utilisateur introuvable.")

    @app.put("/v1/users/{uid}/follow", status_code=status.HTTP_204_NO_CONTENT)
    def follow(uid: str, user: dict = Depends(current_user)):
        _other(uid, user)
        db.follow(user["id"], uid, True)

    @app.delete("/v1/users/{uid}/follow", status_code=status.HTTP_204_NO_CONTENT)
    def unfollow(uid: str, user: dict = Depends(current_user)):
        db.follow(user["id"], uid, False)

    @app.put("/v1/users/{uid}/block", status_code=status.HTTP_204_NO_CONTENT)
    def block(uid: str, user: dict = Depends(current_user)):
        _other(uid, user)
        db.block(user["id"], uid, True)

    @app.delete("/v1/users/{uid}/block", status_code=status.HTTP_204_NO_CONTENT)
    def unblock(uid: str, user: dict = Depends(current_user)):
        db.block(user["id"], uid, False)

    # --- Remarques de bêta -------------------------------------------------------------------

    @app.post("/v1/feedback", status_code=status.HTTP_201_CREATED)
    def feedback(body: FeedbackIn, user: dict = Depends(current_user)):
        """Bouton « Noter une remarque » : l'écran, l'épisode et la minute sont gardés avec le texte."""
        return db.add_feedback(user["id"], body.screen, body.text.strip(), body.episode_id, body.position_s)

    @app.get("/v1/admin/feedback", dependencies=[Depends(require_admin)])
    def admin_feedback():
        return db.list_feedback()

    # --- Administration -----------------------------------------------------------------

    @app.post("/v1/admin/users", status_code=status.HTTP_201_CREATED, dependencies=[Depends(require_admin)])
    def admin_create_user(body: NewUser):
        credits = body.tokens if body.tokens is not None else server_cfg()["tokens"]["welcome_tokens"]
        plan = body.plan or server_cfg()["default"]["plan"]
        if plan not in plans:
            raise HTTPException(422, "Formule inconnue.")
        user, token = db.create_user(body.name, credits, plan)
        user = db.refresh_monthly(user["id"], plans[plan]["monthly_tokens"])
        return {**public_user(user), "token": token, "note": "Conservez ce jeton : il ne sera plus affiché."}

    @app.post("/v1/admin/users/{uid}/tokens", dependencies=[Depends(require_admin)])
    def admin_tokens(uid: str, body: TokenChange):
        """Jetons durables ajoutés ou retirés (recharge, geste commercial)."""
        try:
            return public_user(db.add_credits(uid, body.delta, body.reason))
        except KeyError:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Utilisateur introuvable.")

    @app.post("/v1/admin/users/{uid}/plan", dependencies=[Depends(require_admin)])
    def admin_plan(uid: str, body: PlanChange):
        if body.plan not in plans:
            raise HTTPException(422, "Formule inconnue.")
        try:
            db.set_plan(uid, body.plan)
            # Changement de formule : les jetons du mois passent au niveau de la nouvelle formule.
            return public_user(db.refresh_monthly(uid, plans[body.plan]["monthly_tokens"], force=True))
        except KeyError:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Utilisateur introuvable.")

    @app.get("/v1/admin/reports", dependencies=[Depends(require_admin)])
    def admin_reports():
        return db.open_reports()

    @app.post("/v1/admin/episodes/{eid}/moderate", dependencies=[Depends(require_admin)])
    def admin_moderate(eid: str, body: Moderation):
        if not db.moderate(eid, body.action):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Épisode introuvable.")
        return {"episode_id": eid, "action": body.action}

    return app
