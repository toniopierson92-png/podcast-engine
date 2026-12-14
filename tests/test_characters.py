"""Personnages : préréglages, surcharges, validation (voix du catalogue uniquement)."""

import pytest

from podcast_engine.characters import CharacterError, apply_revoice, resolve_characters
from podcast_engine.models import FORMATS


@pytest.mark.parametrize("fmt", FORMATS)
def test_presets_are_valid(fmt):
    chars = resolve_characters(fmt)
    assert chars[0].role == "presentateur"
    assert len({c.voice for c in chars}) == len(chars)


def test_override_merges_field_by_field():
    chars = resolve_characters("duo_complice", [{"name": "Zoé"}, {"voice": "charon", "tone": "serieux"}])
    assert chars[0].name == "Zoé" and chars[0].voice == "Kore"
    assert chars[1].voice == "Charon" and chars[1].tone == "serieux"


@pytest.mark.parametrize("override, msg", [
    ([{"voice": "MaVoixClonee"}, {}], "inconnue"),
    ([{"role": "expert"}, {}], "presentateur"),
    ([{}, {"voice": "Kore"}], "voix différente"),
    ([{"name": "A"}, {"name": "A"}], "différents"),
    ([{}, {}, {"name": "X", "role": "expert", "voice": "Orus"},
      {"name": "Y", "role": "expert", "voice": "Iapetus"}], "2 ou 3"),
])
def test_invalid_characters(override, msg):
    with pytest.raises(CharacterError, match=msg):
        resolve_characters("duo_complice", override)


def test_revoice_changes_voice_but_keeps_names():
    chars = resolve_characters("debat")
    new = apply_revoice(chars, [{"name": "Thomas", "voice": "Fenrir"}])
    assert [c.name for c in new] == [c.name for c in chars]
    assert next(c for c in new if c.name == "Thomas").voice == "Fenrir"
    with pytest.raises(CharacterError):
        apply_revoice(chars, [{"name": "Inconnu", "voice": "Fenrir"}])


def test_conference_has_a_single_speaker():
    chars = resolve_characters("conference")
    assert len(chars) == 1 and chars[0].role == "presentateur"
    with pytest.raises(CharacterError, match="seul orateur"):
        resolve_characters("conference", [{}, {"name": "B", "role": "expert", "voice": "Puck"}])
