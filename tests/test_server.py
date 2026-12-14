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


def _user(client, credits=200, name="Tony"):
    r = client.post("/v1/admin/users", json={"name": name, "credits": credits},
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
    assert job["reserved_credits"] == 25  # 5 min × 0,05 $ = 25 crédits
    assert client.get("/v1/me", headers=h).json()["credits"] == 175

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
    audio = client.get(f"/v1/episodes/{eid}/audio", headers=h)
    assert audio.status_code == 200 and audio.headers["content-type"] == "audio/mpeg" and audio.content
    assert "intelligence artificielle" in client.get(f"/v1/episodes/{eid}/transcript", headers=h).text
    assert client.get(f"/v1/episodes/{eid}/sources", headers=h).json()["dossier"]["sources"]
    assert [e["id"] for e in client.get("/v1/episodes", headers=h).json()] == [eid]

    # Un autre utilisateur ne voit pas cet épisode.
    h2, _ = _user(client, name="Autre")
    assert client.get(f"/v1/episodes/{eid}/audio", headers=h2).status_code == 404
    assert client.get(f"/v1/jobs/{job['id']}", headers=h2).status_code == 404

    # Changement de voix : nouvel épisode, aucune recherche.
    r = client.post(f"/v1/episodes/{eid}/revoice", headers=h,
                    json={"characters": [{"name": "Marc", "voice": "Achird"}]})
    assert r.status_code == 202, r.text
    assert app.state.worker.run_once()
    rv = client.get(f"/v1/jobs/{r.json()['id']}", headers=h).json()
    assert rv["status"] == "done", rv["error"]
    assert rv["episode_id"] != eid
    sources_report = client.get(f"/v1/episodes/{rv['episode_id']}", headers=h).json()
    assert any(c["voice"] == "Achird" for c in sources_report["params"]["characters"])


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
    assert client.get("/v1/me", headers=h).json()["credits"] == 5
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
