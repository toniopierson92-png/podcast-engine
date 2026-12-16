"""Serveur HTTP (phase 2), en mode mock : API, file d'attente, crédits, accès."""

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from conftest import requires_ffmpeg  # noqa: E402
from podcast_engine.server.app import create_app  # noqa: E402

ADMIN = "admin-secret-test"


@pytest.fixture
def server(settings, tmp_path):
    app = create_app(settings, data_dir=tmp_path / "data", mock=True, admin_token=ADMIN, start_worker=False)
    with TestClient(app) as client:
        yield client, app


def _user(client, tokens=None, name="Tony", plan="plus"):
    """Par défaut : formule Plus (30 jetons du mois) et le jeton de bienvenue."""
    r = client.post("/v1/admin/users", json={"name": name, "tokens": tokens, "plan": plan},
                    headers={"Authorization": f"Bearer {ADMIN}"})
    assert r.status_code == 201
    return {"Authorization": f"Bearer {r.json()['token']}"}, r.json()


def test_public_endpoints(server):
    client, _ = server
    assert client.get("/health").json()["status"] == "ok"
    assert len(client.get("/v1/voices").json()) == 30
    assert {f["id"] for f in client.get("/v1/formats").json()} == {
        "duo_complice", "interview_expert", "debat", "table_ronde", "conference"}


def test_auth_required_and_admin_only(server):
    client, _ = server
    assert client.get("/v1/me").status_code == 401
    assert client.get("/v1/me", headers={"Authorization": "Bearer faux"}).status_code == 401
    h, _ = _user(client)
    assert client.post("/v1/admin/users", json={"name": "x"}, headers=h).status_code == 403
    me = client.get("/v1/me", headers=h).json()
    assert me["tokens"]["total"] == 31 and me["tokens"]["monthly"] == 30 and "token" not in me


@requires_ffmpeg
def test_full_episode_flow_and_tokens(server):
    client, app = server
    h, _ = _user(client, tokens=0)
    r = client.post("/v1/episodes", headers=h, json={
        "subject": "Pourquoi le ciel est bleu", "duration_min": 5, "format": "interview_expert",
        "pace": "pose", "voice_quality": "standard"})
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["status"] == "queued" and job["queue_position"] == 1
    assert job["tokens"] == 1  # 5 min = 1 jeton
    assert client.get("/v1/me", headers=h).json()["tokens"]["monthly"] == 29

    assert app.state.worker.run_once()
    job = client.get(f"/v1/jobs/{job['id']}", headers=h).json()
    assert job["status"] == "done", job["error"]
    assert job["progress"] and job["episode_id"].startswith("ep_")
    assert job["charged_tokens"] == 1 and "cost_usd" not in job
    assert client.get("/v1/me", headers=h).json()["tokens"]["total"] == 29

    eid = job["episode_id"]
    ep = client.get(f"/v1/episodes/{eid}", headers=h).json()
    assert ep["duration"]["within_tolerance"] and ep["ai_label"]
    assert ep["category"] == "sciences" and ep["keyword"] and ep["is_public"]
    assert ep["chapters"] and all(c["title"] and c["end_s"] > c["start_s"] for c in ep["chapters"])
    audio = client.get(f"/v1/episodes/{eid}/audio", headers=h)
    assert audio.status_code == 200 and audio.headers["content-type"] == "audio/mpeg" and audio.content
    assert "intelligence artificielle" in client.get(f"/v1/episodes/{eid}/transcript", headers=h).text
    assert client.get(f"/v1/episodes/{eid}/sources", headers=h).json()["sources"]
    lib = client.get("/v1/library", headers=h).json()
    assert [e["id"] for e in lib["episodes"]] == [eid] and lib["pending"] == []

    # Publié par défaut : un autre utilisateur l'écoute, mais ne voit pas la tâche.
    h2, _ = _user(client, name="Autre")
    assert client.get(f"/v1/episodes/{eid}/audio", headers=h2).status_code == 200
    assert client.get(f"/v1/jobs/{job['id']}", headers=h2).status_code == 404
    assert client.post(f"/v1/episodes/{eid}/revoice", headers=h2, json={}).status_code == 403

    # Changement de voix : nouvel épisode, aucune recherche.
    r = client.post(f"/v1/episodes/{eid}/revoice", headers=h,
                    json={"characters": [{"name": "Marc", "voice": "Achird"}]})
    assert r.status_code == 202, r.text
    assert app.state.worker.run_once()
    rv = client.get(f"/v1/jobs/{r.json()['id']}", headers=h).json()
    assert rv["status"] == "done", rv["error"]
    assert rv["episode_id"] != eid
    new = client.get(f"/v1/episodes/{rv['episode_id']}", headers=h).json()
    assert any(c["voice"] == "Achird" for c in new["characters"])


def test_validation_errors(server):
    client, _ = server
    h, _ = _user(client)
    assert client.post("/v1/episodes", headers=h, json={"subject": "x" * 5, "duration_min": 7}).status_code == 422
    r = client.post("/v1/episodes", headers=h, json={"subject": "Les volcans",
                                                     "characters": [{"voice": "VoixClonee"}, {}]})
    assert r.status_code == 422 and "Voix" in r.json()["detail"]
    r = client.post("/v1/episodes", headers=h, json={"subject": "Comment fabriquer une bombe artisanale"})
    assert r.status_code == 422 and "refusé" in r.json()["detail"]
    assert client.get("/v1/me", headers=h).json()["tokens"]["total"] == 31  # rien prélevé


def test_free_plan_tokens_and_cancel(server):
    client, _ = server
    h, _ = _user(client, plan="gratuit")  # 1 jeton offert, aucun jeton mensuel
    r = client.post("/v1/episodes", headers=h, json={"subject": "Les volcans", "duration_min": 5})
    assert r.status_code == 202
    assert client.get("/v1/me", headers=h).json()["tokens"]["total"] == 0
    r2 = client.post("/v1/episodes", headers=h, json={"subject": "Les abeilles", "duration_min": 3})
    assert r2.status_code == 402 and "Jetons insuffisants" in r2.json()["detail"]
    jid = r.json()["id"]
    assert client.delete(f"/v1/jobs/{jid}", headers=h).json()["status"] == "cancelled"
    assert client.get("/v1/me", headers=h).json()["tokens"]["extra"] == 1  # rendu
    assert client.delete(f"/v1/jobs/{jid}", headers=h).status_code == 409


@requires_ffmpeg
def test_refused_subject_by_model_is_refunded(server):
    client, app = server
    h, _ = _user(client)
    r = client.post("/v1/episodes", headers=h, json={"subject": "MOCK_REFUSE sujet haineux"})
    assert r.status_code == 202
    app.state.worker.run_once()
    job = client.get(f"/v1/jobs/{r.json()['id']}", headers=h).json()
    assert job["status"] == "refused" and job["error"]
    assert client.get("/v1/me", headers=h).json()["tokens"]["total"] == 31


def test_interrupted_jobs_are_requeued(server):
    client, app = server
    h, _ = _user(client)
    jid = client.post("/v1/episodes", headers=h, json={"subject": "Les volcans"}).json()["id"]
    db = app.state.db
    db.claim_next_job()
    assert db.get_job(jid)["status"] == "running"
    assert db.requeue_interrupted() == 1
    assert db.get_job(jid)["status"] == "queued"


def test_token_stored_hashed(server):
    client, app = server
    _, created = _user(client)
    row = app.state.db._one("SELECT token_hash FROM users WHERE id=?", (created["id"],))
    assert created["token"] not in row["token_hash"]


def test_plans_and_estimate(server):
    client, _ = server
    h, created = _user(client, plan="gratuit")
    assert client.get("/v1/me", headers=h).json()["plan"] == "gratuit"
    r = client.post("/v1/episodes", headers=h, json={"subject": "Les volcans", "duration_min": 10})
    assert r.status_code == 403 and "Plus" in r.json()["detail"]
    r = client.post("/v1/episodes", headers=h, json={"subject": "Les volcans", "duration_min": 60})
    assert r.status_code == 403 and "Premium" in r.json()["detail"]
    r = client.post("/v1/episodes", headers=h,
                    json={"subject": "Les volcans", "duration_min": 5, "voice_quality": "premium"})
    assert r.status_code == 403 and "voix premium" in r.json()["detail"]
    adm = {"Authorization": f"Bearer {ADMIN}"}
    r = client.post(f"/v1/admin/users/{created['id']}/plan", json={"plan": "premium"}, headers=adm)
    assert r.status_code == 200 and r.json()["tokens"]["monthly"] == 60
    r = client.post("/v1/episodes", headers=h, json={"subject": "Les volcans", "duration_min": 60})
    assert r.status_code == 202 and r.json()["tokens"] == 12
    assert client.get("/v1/me", headers=h).json()["tokens"]["total"] == 60 + 1 - 12
    est = lambda d, q: client.post("/v1/estimate", headers=h, json={"duration_min": d, "voice_quality": q}).json()
    assert [est(d, "standard")["tokens"] for d in (3, 5, 10, 20, 30, 60)] == [1, 1, 2, 4, 6, 12]
    assert est(20, "premium")["tokens"] == 8 and est(20, "premium")["allowed_by_plan"]
    plans = {p["id"]: p for p in client.get("/v1/plans").json()}
    assert plans["plus"]["price_eur"] == 12.99 and plans["plus"]["monthly_tokens"] == 30
    assert plans["premium"]["price_eur"] == 24.99 and plans["premium"]["monthly_tokens"] == 60
    assert client.get("/v1/topup").json() == {"tokens": 5, "price_eur": 2.99}


def test_monthly_tokens_reset_but_extra_kept(server):
    client, app = server
    h, created = _user(client, tokens=3)
    db = app.state.db
    jid = client.post("/v1/episodes", headers=h, json={"subject": "Les volcans", "duration_min": 10}).json()["id"]
    t = client.get("/v1/me", headers=h).json()["tokens"]
    assert (t["monthly"], t["extra"]) == (28, 3)  # les jetons du mois partent en premier
    # Nouveau mois : les jetons du mois reviennent à 30 (sans report), les jetons achetés restent.
    db._conn.execute("UPDATE users SET tokens_month='2000-01' WHERE id=?", (created["id"],))
    db._conn.execute("UPDATE jobs SET created_at=946684800 WHERE id=?", (jid,))
    # Une tâche annulée après le changement de mois rend ses jetons en jetons durables.
    client.delete(f"/v1/jobs/{jid}", headers=h)
    me = client.get("/v1/me", headers=h).json()["tokens"]
    assert me["monthly"] == 30 and me["extra"] == 5 and me["renews_on"].endswith("-01")
    adm = {"Authorization": f"Bearer {ADMIN}"}
    r = client.post(f"/v1/admin/users/{created['id']}/tokens", json={"delta": 5, "reason": "recharge"}, headers=adm)
    assert r.json()["tokens"]["extra"] == 10


def test_categories_classify_and_suggestions(server):
    client, _ = server
    h, _ = _user(client)
    cats = client.get("/v1/categories").json()
    assert "sciences" in {c["id"] for c in cats} and all("episodes" in c for c in cats)
    r = client.post("/v1/classify", headers=h, json={"subject": "Pourquoi le ciel est bleu"})
    assert r.status_code == 200 and r.json()["category"] in {c["id"] for c in cats}
    assert client.get("/v1/suggestions", headers=h).json()
    assert client.get("/v1/voices/Kore/sample").status_code == 404  # extraits pas encore générés


@pytest.fixture
def episode(server):
    """Un épisode publié par Tony, et un second utilisateur."""
    client, app = server
    h, owner = _user(client)
    r = client.post("/v1/episodes", headers=h, json={"subject": "Pourquoi le ciel est bleu", "duration_min": 3})
    assert r.status_code == 202, r.text
    assert app.state.worker.run_once()
    job = client.get(f"/v1/jobs/{r.json()['id']}", headers=h).json()
    assert job["status"] == "done", job["error"]
    h2, other = _user(client, name="Léa")
    return client, app, h, owner, h2, other, job["episode_id"]


def _ids(cards):
    return [c["id"] for c in cards]


@requires_ffmpeg
def test_feed_search_saves_and_listens(episode):
    client, _, h, owner, h2, _, eid = episode
    assert _ids(client.get("/v1/feed", headers=h2).json()) == [eid]
    assert _ids(client.get("/v1/feed?tab=nouveautes&category=sciences", headers=h2).json()) == [eid]
    assert client.get("/v1/feed?category=sport", headers=h2).json() == []
    found = client.get("/v1/search?q=ciel bleu", headers=h2).json()
    assert _ids(found["results"]) == [eid] and not found["can_generate"]
    missing = client.get("/v1/search?q=volcans islandais", headers=h2).json()
    assert missing["results"] == [] and missing["can_generate"]

    # Enregistrer, puis écouter : une seule écoute comptée par personne, pas celle de l'auteur.
    assert client.put(f"/v1/episodes/{eid}/save", headers=h2).status_code == 204
    saved = client.get("/v1/library?tab=enregistres", headers=h2).json()["episodes"]
    assert _ids(saved) == [eid] and saved[0]["saved"]
    for pos in (10, 42):
        assert client.put(f"/v1/episodes/{eid}/progress", headers=h2, json={"position_s": pos}).status_code == 204
    client.put(f"/v1/episodes/{eid}/progress", headers=h, json={"position_s": 5})
    card = client.get(f"/v1/episodes/{eid}", headers=h2).json()
    assert card["listens"] == 1 and card["position_s"] == 42
    assert client.get("/v1/me", headers=h2).json()["listening_seconds"] == 42
    assert client.delete(f"/v1/episodes/{eid}/save", headers=h2).status_code == 204
    assert client.get("/v1/library?tab=enregistres", headers=h2).json()["episodes"] == []


@requires_ffmpeg
def test_private_toggle_and_delete(episode):
    client, _, h, _, h2, _, eid = episode
    r = client.patch(f"/v1/episodes/{eid}", headers=h, json={"public": False})
    assert r.status_code == 200 and not r.json()["is_public"]
    assert client.get("/v1/feed", headers=h2).json() == []
    assert client.get(f"/v1/episodes/{eid}", headers=h2).status_code == 404
    assert client.patch(f"/v1/episodes/{eid}", headers=h2, json={"public": True}).status_code == 404
    assert _ids(client.get("/v1/library", headers=h).json()["episodes"]) == [eid]
    assert client.delete(f"/v1/episodes/{eid}", headers=h).status_code == 204
    assert client.get("/v1/library", headers=h).json()["episodes"] == []
    assert client.get(f"/v1/episodes/{eid}", headers=h).status_code == 404


@requires_ffmpeg
def test_private_request_stays_out_of_feed(server):
    client, app = server
    h, _ = _user(client)
    r = client.post("/v1/episodes", headers=h, json={"subject": "Les volcans", "duration_min": 3, "private": True})
    app.state.worker.run_once()
    eid = client.get(f"/v1/jobs/{r.json()['id']}", headers=h).json()["episode_id"]
    h2, _ = _user(client, name="Léa")
    assert client.get("/v1/feed", headers=h2).json() == []
    assert not client.get(f"/v1/episodes/{eid}", headers=h).json()["is_public"]


@requires_ffmpeg
def test_follow_and_block(episode):
    client, _, h, owner, h2, other, eid = episode
    uid = owner["id"]
    assert client.get("/v1/feed?tab=abonnements", headers=h2).json() == []
    assert client.put(f"/v1/users/{uid}/follow", headers=h2).status_code == 204
    assert _ids(client.get("/v1/feed?tab=abonnements", headers=h2).json()) == [eid]
    prof = client.get(f"/v1/users/{uid}", headers=h2).json()
    assert prof["followers"] == 1 and prof["followed_by_me"] and prof["episodes"] == 1
    assert client.put(f"/v1/users/{other['id']}/follow", headers=h2).status_code == 404  # soi-même

    # Bloquer retire l'abonnement et cache ses épisodes partout.
    assert client.put(f"/v1/users/{uid}/block", headers=h2).status_code == 204
    assert client.get("/v1/feed", headers=h2).json() == []
    assert client.get("/v1/search?q=ciel", headers=h2).json()["results"] == []
    assert client.get(f"/v1/episodes/{eid}", headers=h2).status_code == 404
    assert client.get(f"/v1/users/{uid}", headers=h2).json()["followers"] == 0
    assert client.delete(f"/v1/users/{uid}/block", headers=h2).status_code == 204
    assert _ids(client.get("/v1/feed", headers=h2).json()) == [eid]


@requires_ffmpeg
def test_reports_hide_then_moderation(episode):
    client, _, h, _, h2, _, eid = episode
    adm = {"Authorization": f"Bearer {ADMIN}"}
    assert client.post(f"/v1/episodes/{eid}/report", headers=h, json={"reason": "test"}).status_code == 409
    reporters = [h2] + [_user(client, name=f"U{i}")[0] for i in range(2)]
    results = [client.post(f"/v1/episodes/{eid}/report", headers=r, json={"reason": "faux"}).json()
               for r in reporters]
    # Signaler deux fois ne compte qu'une fois.
    client.post(f"/v1/episodes/{eid}/report", headers=h2, json={"reason": "encore"})
    assert [r["hidden"] for r in results] == [False, False, True]
    assert client.get("/v1/feed", headers=h2).json() == []
    assert client.get(f"/v1/episodes/{eid}", headers=h).status_code == 200  # l'auteur le voit toujours
    reports = client.get("/v1/admin/reports", headers=adm).json()
    assert reports[0]["episode_id"] == eid and reports[0]["reports"] == 3
    assert client.post(f"/v1/admin/episodes/{eid}/moderate", headers=adm, json={"action": "restore"}).status_code == 200
    assert _ids(client.get("/v1/feed", headers=h2).json()) == [eid]
    assert client.get("/v1/admin/reports", headers=adm).json() == []
    client.post(f"/v1/admin/episodes/{eid}/moderate", headers=adm, json={"action": "remove"})
    assert client.get(f"/v1/episodes/{eid}", headers=h).status_code == 404


@requires_ffmpeg
def test_voice_samples(server, settings, tmp_path):
    from podcast_engine.providers.mock import MockTTS
    from podcast_engine.server.samples import generate_samples

    client, _ = server
    made = generate_samples(MockTTS(), settings, tmp_path / "data" / "voice_samples", progress=lambda _m: None)
    assert len(made) == 30
    assert generate_samples(MockTTS(), settings, tmp_path / "data" / "voice_samples", progress=lambda _m: None) == []
    r = client.get("/v1/voices/kore/sample")
    assert r.status_code == 200 and r.headers["content-type"] == "audio/mpeg"
    assert all(v["sample"] for v in client.get("/v1/voices").json())



@requires_ffmpeg
def test_existing_subject_is_proposed_before_creating(episode):
    client, _, h, _, h2, _, eid = episode
    # Mêmes notions, autres mots : l'appli propose l'épisode existant, sans prendre de jeton.
    r = client.post("/v1/episodes", headers=h2, json={"subject": "La couleur du ciel", "duration_min": 5})
    assert r.status_code == 409 and [e["id"] for e in r.json()["similar"]] == [eid]
    assert client.get("/v1/me", headers=h2).json()["tokens"]["total"] == 31
    assert _ids(client.get("/v1/similar?subject=Pourquoi le ciel est-il bleu", headers=h2).json()) == [eid]
    info = client.post("/v1/classify", headers=h2, json={"subject": "La couleur du ciel"}).json()
    assert _ids(info["similar"]) == [eid]
    # Sujet différent : rien à proposer.
    assert client.get("/v1/similar?subject=Les volcans islandais", headers=h2).json() == []
    # « Créer ma version » : force = true.
    r = client.post("/v1/episodes", headers=h2,
                    json={"subject": "La couleur du ciel", "duration_min": 5, "force": True})
    assert r.status_code == 202
    # Un épisode privé n'est jamais proposé.
    client.patch(f"/v1/episodes/{eid}", headers=h, json={"public": False})
    assert client.get("/v1/similar?subject=La couleur du ciel", headers=h2).json() == []



def test_similar_ignores_a_single_generic_word_in_common(server):
    from podcast_engine.text_utils import topic_words

    _, app = server
    db = app.state.db
    user, _ = db.create_user("A", 0, "plus")
    for i, subject in enumerate(["La guerre de Cent Ans", "La chute de Constantinople", "L'histoire du chocolat",
                                 "Pourquoi le ciel est bleu"]):
        db._conn.execute("INSERT INTO episodes (id, user_id, job_id, title, created_at, search_text) "
                         "VALUES (?,?,?,?,?,?)", (f"ep{i}", user["id"], "j", subject, 1e10,
                                                  " ".join(sorted(topic_words(subject)))))
    find = lambda q: [r["id"] for r in db.similar("x", topic_words(q), min_score=0.5, limit=3,
                                                   max_age_s=1e12, news_max_age_s=1e12)]
    assert find("La guerre en Ukraine") == []
    assert find("La chute de Rome") == []
    assert find("Histoire de la bourse") == []
    assert find("La couleur du ciel bleu") == ["ep3"]
    assert find("Constantinople") == ["ep1"]


@requires_ffmpeg
def test_feedback_and_import(episode, tmp_path):
    from podcast_engine.cli import main

    client, app, h, owner, _, _, eid = episode
    r = client.post("/v1/feedback", headers=h, json={"screen": "lecteur", "text": "voix trop rapide",
                                                      "episode_id": eid, "position_s": 75})
    assert r.status_code == 201
    fb = client.get("/v1/admin/feedback", headers={"Authorization": f"Bearer {ADMIN}"}).json()
    assert fb[0]["text"] == "voix trop rapide" and fb[0]["episode_title"]
    # Réimporter le dossier d'un épisode existant l'ajoute au feed.
    src = app.state.storage.local_path(eid)
    args = ["import-episodes", str(src), "--user-id", owner["id"], "--data-dir", str(tmp_path / "data")]
    # Un épisode simulé n'est importé que sur demande.
    assert main(args) == 0
    assert len(client.get("/v1/library", headers=h).json()["episodes"]) == 1
    assert main(args + ["--include-mock"]) == 0
    assert len(client.get("/v1/library", headers=h).json()["episodes"]) == 2


def test_cover_keyword_fallback():
    from podcast_engine.server.worker import cover_keyword, episode_from_report

    assert cover_keyword("Pourquoi le ciel est bleu ?") in ("Ciel", "Bleu")
    assert cover_keyword("La chute de Constantinople") == "Constantinople"
    report = {"title": "Les volcans", "params": {"subject": "les volcans"}, "duration": {"actual_s": 60}}
    assert episode_from_report("ep_x", report, {})["keyword"] == "Volcans"


@requires_ffmpeg
def test_playlists(episode):
    client, _, h, _, h2, _, eid = episode
    pl = client.post("/v1/playlists", headers=h2, json={"name": "  Sciences du soir "}).json()
    assert pl["name"] == "Sciences du soir" and pl["count"] == 0
    assert client.put(f"/v1/playlists/{pl['id']}/episodes/{eid}", headers=h2).status_code == 204
    assert client.put(f"/v1/playlists/{pl['id']}/episodes/{eid}", headers=h2).status_code == 204  # idempotent
    mine = client.get(f"/v1/playlists?episode_id={eid}", headers=h2).json()
    assert mine[0]["count"] == 1 and mine[0]["contains"] and mine[0]["keyword"]
    detail = client.get(f"/v1/playlists/{pl['id']}", headers=h2).json()
    assert _ids(detail["episodes"]) == [eid]
    # Les playlists sont privées : un autre utilisateur ne les voit pas et ne peut pas les modifier.
    assert client.get("/v1/playlists", headers=h).json() == []
    assert client.get(f"/v1/playlists/{pl['id']}", headers=h).status_code == 404
    assert client.put(f"/v1/playlists/{pl['id']}/episodes/{eid}", headers=h).status_code == 404
    assert client.patch(f"/v1/playlists/{pl['id']}", headers=h2, json={"name": "Soirée"}).json()["name"] == "Soirée"
    assert client.delete(f"/v1/playlists/{pl['id']}/episodes/{eid}", headers=h2).status_code == 204
    assert client.get(f"/v1/playlists/{pl['id']}", headers=h2).json()["episodes"] == []
    assert client.delete(f"/v1/playlists/{pl['id']}", headers=h2).status_code == 204
    assert client.get("/v1/playlists", headers=h2).json() == []


def test_rename_and_delete_account(server):
    client, _ = server
    h, _ = _user(client)
    assert client.patch("/v1/me", headers=h, json={"name": "  Tony P. "}).json()["name"] == "Tony P."
    assert client.patch("/v1/me", headers=h, json={"name": "   "}).status_code == 422
    client.post("/v1/playlists", headers=h, json={"name": "À garder"})
    assert client.delete("/v1/me", headers=h).status_code == 204
    # Le jeton ne marche plus.
    assert client.get("/v1/me", headers=h).status_code == 401
