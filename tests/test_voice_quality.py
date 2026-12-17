from podcast_engine.models import Line, Scene, Script
from podcast_engine.pipeline.voice import line_style, plan_tts_calls


def test_line_style_adds_direction():
    assert line_style("présentatrice", "étonnée.") == "présentatrice ; ici : étonnée"
    assert line_style("présentatrice", "") == "présentatrice"


def test_direction_reaches_tts_but_is_never_spoken():
    scene = Scene("s1", "dialogue", ["A", "B"], 0, [Line("A", "Ah bon ?", "surprise"), Line("B", "Oui.")])
    turns = plan_tts_calls(scene, {"A": "base A", "B": "base B"}, 500)[0].turns
    assert turns[0].text == "Ah bon ?" and turns[0].style == "base A ; ici : surprise"
    assert turns[1].style == "base B"


def test_direction_roundtrip():
    s = Script("t", [Scene("s1", "dialogue", ["A"], 0, [Line("A", "x", "posé")])])
    assert Script.from_dict(s.to_dict()).scenes[0].lines[0].direction == "posé"
    old = {"title": "t", "scenes": [{"id": "s1", "kind": "dialogue", "speakers": ["A"], "target_words": 0,
                                     "lines": [{"speaker": "A", "text": "x"}]}]}
    assert Script.from_dict(old).scenes[0].lines[0].direction == ""


def test_voice_test_mock(tmp_path, settings):
    from podcast_engine.providers.factory import build_providers
    from podcast_engine.voice_test import run_voice_test

    out = tmp_path / "vt"
    run_voice_test(build_providers(settings, mock=True).tts, settings, out, only=[1, 2], progress=lambda *_: None)
    assert sorted(p.name for p in out.iterdir()) == ["Extrait A.mp3", "Extrait B.mp3", "cle.txt"]
