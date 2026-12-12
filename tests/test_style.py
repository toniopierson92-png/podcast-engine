"""Consignes de style (« note du réalisateur ») et balises de jeu."""

from podcast_engine.characters import resolve_characters
from podcast_engine.models import Character, Line, Scene
from podcast_engine.pipeline.voice import director_notes, plan_tts_calls, style_for
from podcast_engine.text_utils import tags_to_transcript, tags_to_tts


def test_style_built_from_role_tone_pace():
    c = Character("Hugo", "sceptique", "Puck", "humoristique", "dynamique")
    style = style_for(c)
    assert "skeptical" in style and "witty" in style and "brisk" in style


def test_style_identical_across_scenes():
    chars = resolve_characters("debat")
    styles = director_notes(chars)
    presenter = chars[0].name
    s1 = Scene("s01", "intro", [presenter], 0, [Line(presenter, "Bonjour")])
    s2 = Scene("s02", "dialogue", [presenter, chars[1].name], 0,
               [Line(presenter, "Question ?"), Line(chars[1].name, "Réponse.")])
    t1 = plan_tts_calls(s1, styles, 550)[0].turns[0]
    t2 = plan_tts_calls(s2, styles, 550)[0].turns[0]
    assert t1.style == t2.style == styles[presenter]


def test_style_differs_between_characters():
    chars = resolve_characters("duo_complice")
    notes = director_notes(chars)
    assert notes[chars[0].name] != notes[chars[1].name]


def test_tags_converted_to_gemini_syntax():
    assert tags_to_tts("[rire] Ah oui ! [pause] Attends…") == "<laugh> Ah oui ! <short pause> Attends…"
    assert tags_to_tts("Bon [chante fort] d'accord") == "Bon d'accord"  # balise inconnue retirée
    assert tags_to_transcript("[rire] Ah") == "*(rire)* Ah"
