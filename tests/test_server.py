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


def _user(client, credits=200, name="Tony", plan=None):
    r = client.post("/v1/admin/users", json={"name": name, "credits": credits, "plan": plan},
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
    assert me["credits"] == 200 and "token" not in me


@requires_ffmpeg
def test_full_episode_flow_and_credits(server):
    client, app = server
    h, _ = _user(client, credits=200)
    r = client.post("/v1/episodes", headers=h, json={
        "subject": "Pourquoi le ciel est bleu", "duration_min": 5, "format": "interview_expert",
        "pace": "pose", "voice_quality": "standard"})
    assert r.status_code == 202, r.text
    job = r.json()
    assert job["status"] == "queued" and job["queue_position"] == 1
    # Estimation 0,05 $ + 5 × 0,025 $ = 18 crédits, réservé × 1,3 = 24.
    assert job["estimated_credits"] == 18 and job["reserved_credits"] == 24
    assert client.get("/v1/me", headers=h).json()["credits"] == 176

    assert app.state.worker.run_once()
    job = client.get(f"/v1/jobs/{job['id']}", headers=h).json()
    assert job["status"] == "done", job["error"]
    assert job["progress"] and job["episode_id"].startswith("ep_")
    assert 0 < job["charged_credits"] <= job["reserved_credits"]
    # Le surplus réservé est rendu.
    assert client.get("/v1/me", headers=h).json()["credits"] == 200 - job["charged_credits"]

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
    assert client.get("/v1/me", headers=h).json()["credits"] == 200  # rien réservé


def test_insufficient_credits_and_cancel(server):
    client, _ = server
    h, _ = _user(client, credits=30)
    r = client.post("/v1/episodes", headers=h, json={"subject": "Les volcans", "duration_min": 10})
    assert r.status_code == 402
    r = client.post("/v1/episodes", headers=h, json={"subject": "Les volcans", "duration_min": 5})
    assert r.status_code == 202
    assert client.get("/v1/me", headers=h).json()["credits"] == 6
    jid = r.json()["id"]
    assert client.delete(f"/v1/jobs/{jid}", headers=h).json()["status"] == "cancelled"
    assert client.get("/v1/me", headers=h).json()["credits"] == 30  # remboursé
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
    assert client.get("/v1/me", headers=h).json()["credits"] == 200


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
    h, created = _user(client, credits=5000)
    assert client.get("/v1/me", headers=h).json()["plan"] == "decouverte"
    r = client.post("/v1/episodes", headers=h, json={"subject": "Les volcans", "duration_min": 60})
    assert r.status_code == 403 and "Premium" in r.json()["detail"]
    r = client.post("/v1/episodes", headers=h, json={"subject": "Les volcans", "duration_min": 30})
    assert r.status_code == 403 and "Plus" in r.json()["detail"]
    adm = {"Authorization": f"Bearer {ADMIN}"}
    assert client.post(f"/v1/admin/users/{created['id']}/plan", json={"plan": "premium"},
                       headers=adm).status_code == 200
    assert client.post("/v1/episodes", headers=h,
                       json={"subject": "Les volcans", "duration_min": 60}).status_code == 202
    est = client.post("/v1/estimate", headers=h, json={"duration_min": 20, "voice_quality": "standard"}).json()
    assert est["estimated_usd"] == pytest.approx(0.55) and est["reserved_credits"] >= est["estimated_credits"]
    assert {p["id"] for p in client.get("/v1/plans").json()} == {"decouverte", "plus", "premium"}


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
