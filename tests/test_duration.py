"""Calcul de durée et ajustement de longueur du script."""

from podcast_engine.characters import resolve_characters
from podcast_engine.costs import CostTracker, Usage
from podcast_engine.models import Line, Scene, Script
from podcast_engine.pipeline.script import adjust_length, length_deviation, plan_scenes
from podcast_engine.providers.base import LLMProvider, LLMResult
from podcast_engine.providers.mock import mock_lines_for_scene
from podcast_engine.text_utils import count_words


def test_count_words_ignores_stage_tags():
    assert count_words("[rire] Bonjour à tous, c'est parti !") == 5
    assert count_words("Aujourd’hui, l'arc-en-ciel [pause] brille.") == 3


def test_target_words_follow_150_wpm():
    chars = resolve_characters("duo_complice")
    for duration in (5, 10, 20, 30):
        total = sum(s.target_words for s in plan_scenes(chars, duration, 150, False))
        assert abs(total - duration * 150) / (duration * 150) < 0.01


def test_length_deviation():
    script = Script("t", [Scene("s01", "intro", ["A"], 100, [Line("A", " ".join(["mot"] * 90))])])
    assert round(length_deviation(script, 100), 2) == -0.10


class ShortThenRightLLM(LLMProvider):
    """Écrit un script trop court, puis à la bonne longueur après ajustement."""

    def __init__(self):
        self.calls = 0

    def generate(self, req):
        self.calls += 1
        scenes = []
        for s in req.hints["skeleton"]:
            lines = mock_lines_for_scene(s, "t")
            scenes.append({"id": s.id, "lines": lines})
        return LLMResult(text="", usage=Usage(10, 10), data={"title": "t", "scenes": scenes})


class Quiet:
    def info(self, *_):
        pass


def test_adjust_length_triggers_above_10_percent():
    chars = resolve_characters("duo_complice")
    skeleton = plan_scenes(chars, 5, 150, False)
    short = Script("t", [Scene(s.id, s.kind, s.speakers, s.target_words,
                               [Line(s.speakers[0], "Bonjour à tous.")]) for s in skeleton])
    llm = ShortThenRightLLM()
    fixed = adjust_length(llm, short, target_words=750, dossier={}, characters=chars, model="mock",
                          thinking=None, tracker=CostTracker(), progress=Quiet())
    assert llm.calls == 1
    assert abs(length_deviation(fixed, 750)) <= 0.10


def test_adjust_length_skipped_when_within_tolerance():
    chars = resolve_characters("duo_complice")
    skeleton = plan_scenes(chars, 5, 150, False)
    ok = Script("t", [Scene(s.id, s.kind, s.speakers, s.target_words,
                            [Line(l["speaker"], l["text"], l.get("jeu", "")) for l in mock_lines_for_scene(s, "t")]) for s in skeleton])
    llm = ShortThenRightLLM()
    adjust_length(llm, ok, target_words=750, dossier={}, characters=chars, model="mock",
                  thinking=None, tracker=CostTracker(), progress=Quiet())
    assert llm.calls == 0
