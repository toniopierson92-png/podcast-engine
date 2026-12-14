"""Découpage en scènes : jamais plus de 2 voix par appel TTS."""

import pytest

from podcast_engine.characters import resolve_characters
from podcast_engine.models import DURATIONS, FORMATS, Line, Scene, Script
from podcast_engine.pipeline.script import enforce_voice_limits, merge_with_skeleton, plan_scenes
from podcast_engine.pipeline.voice import director_notes, plan_tts_calls
from podcast_engine.providers.mock import MockTTS
from podcast_engine.providers.base import TTSTurn


@pytest.mark.parametrize("fmt", FORMATS)
@pytest.mark.parametrize("duration", DURATIONS)
def test_skeleton_respects_two_voices(fmt, duration):
    chars = resolve_characters(fmt)
    scenes = plan_scenes(chars, duration, 150, trio_scene=fmt in ("debat", "table_ronde"))
    presenter = chars[0].name
    assert scenes[0].kind == "intro" and scenes[0].speakers == [presenter]
    assert scenes[-1].kind == "conclusion" and scenes[-1].speakers == [presenter]
    for s in scenes:
        if s.tts_mode == "dialogue":
            assert len(s.speakers) <= 2
            assert presenter in s.speakers
        else:
            assert s.kind == "trio"
    if fmt == "conference":
        assert all(s.speakers == [presenter] for s in scenes)
    # L'intro et la conclusion restent courtes, même pour une heure.
    assert scenes[0].target_words <= 300 and scenes[-1].target_words <= 260
    # Tous les intervenants ont la parole.
    assert {n for s in scenes for n in s.speakers} == {c.name for c in chars}
    assert abs(sum(s.target_words for s in scenes) - duration * 150) <= len(scenes)


def test_trio_only_when_three_characters_and_long_enough():
    chars = resolve_characters("debat")
    assert not any(s.kind == "trio" for s in plan_scenes(chars, 5, 150, True))
    assert any(s.kind == "trio" for s in plan_scenes(chars, 20, 150, True))
    duo = resolve_characters("duo_complice")
    assert not any(s.kind == "trio" for s in plan_scenes(duo, 20, 150, True))


def test_enforce_converts_three_voice_scene():
    script = Script("t", [Scene("s02", "dialogue", ["A", "B"], 100, [
        Line("A", "un"), Line("B", "deux"), Line("C", "trois"), Line("X", "inconnu")])])
    warnings = enforce_voice_limits(script, ["A", "B", "C"])
    assert script.scenes[0].tts_mode == "line_by_line"
    assert all(l.speaker != "X" for l in script.scenes[0].lines)
    assert len(warnings) == 2


def test_merge_with_skeleton_matches_by_position_when_ids_differ():
    skeleton = [Scene("s01", "intro", ["A"], 10), Scene("s02", "dialogue", ["A", "B"], 10)]
    data = {"title": "T", "scenes": [{"id": "x", "lines": [{"speaker": "A", "text": "Bonjour"}]},
                                     {"id": "y", "lines": [{"speaker": "B", "text": "Salut"}]}]}
    script = merge_with_skeleton(data, skeleton, ["A", "B"])
    assert [s.id for s in script.scenes] == ["s01", "s02"]
    assert script.scenes[1].lines[0].speaker == "B"


def _scene(n_lines, speakers, mode="dialogue", words_per_line=20):
    text = " ".join(["mot"] * words_per_line)
    lines = [Line(speakers[i % len(speakers)], text) for i in range(n_lines)]
    return Scene("s01", "dialogue", speakers, 0, lines, tts_mode=mode)


def test_tts_calls_never_exceed_two_voices_or_word_limit():
    chars = resolve_characters("table_ronde")
    styles = director_notes(chars)
    names = [c.name for c in chars]
    # Scène à 3 voix forcée en mode dialogue : le découpage doit quand même couper.
    scene = _scene(30, names, mode="dialogue")
    calls = plan_tts_calls(scene, styles, max_words=100)
    for call in calls:
        assert len({t.speaker for t in call.turns}) <= 2
        assert sum(len(t.text.split()) for t in call.turns) <= 100
    assert sum(len(c.turns) for c in calls) == 30


def test_trio_scene_grouped_into_two_voice_calls():
    chars = resolve_characters("debat")
    a, b, c = (ch.name for ch in chars)
    text = "mot " * 10
    order = [a, b, a, b, c, a, c, b]
    scene = Scene("s05", "trio", [a, b, c], 0, [Line(s, text) for s in order], tts_mode="line_by_line")
    calls = plan_tts_calls(scene, director_notes(chars), 550)
    assert all(len({t.speaker for t in call.turns}) <= 2 for call in calls)
    assert [t.speaker for call in calls for t in call.turns] == order  # ordre préservé
    assert len(calls) == 3  # [a b a b] [c a c] [b] au lieu de 8 appels


def test_mock_tts_rejects_three_voices():
    tts = MockTTS()
    turns = [TTSTurn("A", "un"), TTSTurn("B", "deux"), TTSTurn("C", "trois")]
    with pytest.raises(ValueError):
        tts.synthesize(turns, {"A": "Kore", "B": "Puck", "C": "Charon"}, "mock")


def test_long_script_is_written_in_batches():
    from podcast_engine.pipeline.script import MAX_WORDS_PER_CALL, batch_skeleton

    chars = resolve_characters("debat")
    skeleton = plan_scenes(chars, 60, 150, trio_scene=True)
    batches = batch_skeleton(skeleton)
    assert len(batches) >= 3
    assert [s.id for b in batches for s in b] == [s.id for s in skeleton]
    assert all(sum(s.target_words for s in b) <= MAX_WORDS_PER_CALL or len(b) == 1 for b in batches)
    assert len(batch_skeleton(plan_scenes(chars, 10, 150, True))) == 1
