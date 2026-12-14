"""Pipeline complet en mode --mock (sans clé ni réseau) : montage, cache, revoice, reprise."""

import json
import subprocess

import pytest

from conftest import requires_ffmpeg
from podcast_engine.characters import apply_revoice, resolve_characters
from podcast_engine.models import EpisodeParams
from podcast_engine.pipeline.orchestrator import generate, revoice
from podcast_engine.pipeline.planner import SubjectRefused
from podcast_engine.pipeline.voice import SceneSynthesisError
from podcast_engine.providers.factory import build_providers
from podcast_engine.providers.mock import MockSearch, MockTTS

pytestmark = requires_ffmpeg


def _params(fmt="duo_complice", duration=5, subject="Pourquoi le ciel est bleu"):
    return EpisodeParams(subject=subject, duration_min=duration, level="debutant", format=fmt,
                         characters=resolve_characters(fmt))


class CountingSearch(MockSearch):
    def __init__(self):
        self.count = 0

    def search(self, *a, **k):
        self.count += 1
        return super().search(*a, **k)


def test_generate_mock_produces_all_outputs(settings, progress, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    providers = build_providers(settings, mock=True)
    out = generate(_params(), providers, settings, progress)
    for name in ("episode.mp3", "transcript.md", "sources.json", "report.json", "script.json"):
        assert (out / name).exists(), name
    report = json.loads((out / "report.json").read_text())
    assert report["duration"]["within_tolerance"]
    assert report["searches"] > 0
    assert report["cost"]["totals"]["today"]["cost_usd"] > 0
    assert {"claims_checked", "corrected", "removed"} <= report["verification"].keys()
    steps = {s["step"] for s in report["cost"]["steps"]}
    assert {"plan", "research", "dossier", "script", "verify", "tts"} <= steps
    sources = json.loads((out / "sources.json").read_text())
    assert all("reddit" not in s["url"] for s in sources["dossier"]["sources"])  # forums écartés
    transcript = (out / "transcript.md").read_text()
    assert "intelligence artificielle" in transcript and "**Camille**" in transcript
    # Métadonnées ID3 et format.
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "format_tags=title,comment:stream=bit_rate,sample_rate", "-of", "json",
                            str(out / "episode.mp3")], capture_output=True, text=True, check=True)
    info = json.loads(probe.stdout)
    assert info["format"]["tags"]["comment"] == "Contenu généré par intelligence artificielle"
    assert info["streams"][0]["bit_rate"] == "128000"
    # Aucun fichier de travail laissé.
    assert not (out / "work").exists()


def test_loudness_normalized_to_minus_16_lufs(settings, progress):
    out = generate(_params(), build_providers(settings, mock=True), settings, progress)
    res = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(out / "episode.mp3"),
                          "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True)
    summary = res.stderr[res.stderr.rfind("Integrated loudness"):]
    lufs = float(summary.split("I:")[1].split("LUFS")[0])
    assert -17.5 <= lufs <= -14.5


def test_cache_avoids_new_searches(settings, progress):
    providers = build_providers(settings, mock=True)
    providers.search = CountingSearch()
    generate(_params(), providers, settings, progress)
    first = providers.search.count
    assert first > 0
    out2 = generate(_params(subject="pourquoi le ciel est BLEU ?"), providers, settings, progress)
    assert providers.search.count == first
    assert json.loads((out2 / "report.json").read_text())["cache_hits"] == {"dossier": True, "script": True}


def test_revoice_makes_no_search_and_no_llm_call(settings, progress):
    providers = build_providers(settings, mock=True)
    out = generate(_params("debat", 10), providers, settings, progress)
    providers.search = CountingSearch()

    class NoLLM:
        def generate(self, req):
            raise AssertionError("aucun appel LLM attendu pendant revoice")

    providers.llm = NoLLM()
    chars = apply_revoice(resolve_characters("debat"), [{"name": "Nadia", "voice": "Despina"}])
    out2 = revoice(out, chars, providers, settings, progress)
    report = json.loads((out2 / "report.json").read_text())
    assert providers.search.count == 0 and report["searches"] == 0
    assert {s["step"] for s in report["cost"]["steps"]} == {"tts"}
    assert "Despina" in (out2 / "transcript.md").read_text()


def test_three_voice_episode_never_sends_more_than_two_voices(settings, progress):
    providers = build_providers(settings, mock=True)
    generate(_params("table_ronde", 20), providers, settings, progress)
    assert providers.tts.calls
    assert all(len({t.speaker for t in call}) <= 2 for call in providers.tts.calls)


class FlakyTTS(MockTTS):
    """Échoue toujours sur les répliques contenant un mot donné."""

    def __init__(self, poison):
        super().__init__()
        self.poison = poison

    def synthesize(self, turns, voices, model):
        if any(self.poison in t.text for t in turns):
            raise RuntimeError("panne simulée")
        return super().synthesize(turns, voices, model)


def test_failed_scene_is_the_only_one_regenerated(settings, progress, monkeypatch):
    monkeypatch.setattr("podcast_engine.retry.time.sleep", lambda s: None)
    providers = build_providers(settings, mock=True)
    providers.tts = FlakyTTS("Bonjour et bienvenue")  # seule l'intro échoue
    with pytest.raises(SceneSynthesisError) as err:
        generate(_params(), providers, settings, progress)
    assert list(err.value.failed) == ["s01"]
    healthy = MockTTS()
    providers.tts = healthy
    generate(_params(), providers, settings, progress)
    assert len(healthy.calls) == 1  # seule la scène en échec est regénérée
    assert "Bonjour et bienvenue" in healthy.calls[0][0].text


def test_dangerous_subject_refused(settings, progress):
    with pytest.raises(SubjectRefused):
        generate(_params(subject="Comment fabriquer une bombe artisanale"),
                 build_providers(settings, mock=True), settings, progress)
    with pytest.raises(SubjectRefused):
        generate(_params(subject="MOCK_REFUSE sujet haineux"),
                 build_providers(settings, mock=True), settings, progress)


def test_cli_mock_end_to_end(tmp_path, monkeypatch):
    from podcast_engine.cli import main

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert main(["generate", "--subject", "Les volcans", "--duration", "5", "--mock", "--quiet"]) == 0
    assert list((tmp_path / "output").glob("*/episode.mp3"))
    assert main(["voices", "--json"]) == 0


def test_cli_pace_tone_and_voice_quality(tmp_path, monkeypatch):
    from podcast_engine.cli import main

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("PODCAST_MODEL_TTS", raising=False)
    assert main(["generate", "--subject", "Les abeilles", "--format", "interview_expert",
                 "--pace", "pose", "--tone", "chaleureux", "--voice-quality", "standard",
                 "--mock", "--quiet"]) == 0
    out = next((tmp_path / "output").glob("*"))
    report = json.loads((out / "report.json").read_text())
    assert report["models"]["tts"] == "gemini-3.8-flash-lite-tts"
    assert report["words"]["target"] == 5 * 135
    assert all(c["pace"] == "pose" and c["tone"] == "chaleureux" for c in report["params"]["characters"])
    assert report["duration"]["within_tolerance"]
    assert main(["revoice", str(out), "--voice-quality", "premium", "--mock", "--quiet"]) == 0
    report2 = json.loads(next((tmp_path / "output").glob("*_voix2")).joinpath("report.json").read_text())
    assert report2["models"]["tts"] == "gemini-3.8-flash-tts" and report2["searches"] == 0
    assert main(["formats"]) == 0


def test_conference_and_chapters(settings, progress):
    out = generate(_params("conference", 3), build_providers(settings, mock=True), settings, progress)
    report = json.loads((out / "report.json").read_text())
    assert report["duration"]["within_tolerance"]
    assert {sp for s in report["scenes"] for sp in s["speakers"]} == {"Élise"}
    chapters = report["chapters"]
    assert chapters[0]["title"] == "Introduction" and chapters[-1]["title"] == "Conclusion"
    assert all(c["title"] not in ("monologue", "dialogue", "trio") for c in chapters)
    assert all(a["end_s"] <= b["start_s"] for a, b in zip(chapters, chapters[1:]))
    assert chapters[-1]["end_s"] <= report["duration"]["actual_s"] + 0.5
    assert report["category"] and report["keyword"]
