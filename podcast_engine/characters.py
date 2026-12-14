"""Personnages : préréglages, surcharges utilisateur et validation.

Seules les voix prédéfinies du catalogue Gemini sont acceptées (pas de clonage de voix).
"""

from __future__ import annotations

import json
from pathlib import Path

from podcast_engine.config import load_toml
from podcast_engine.models import FORMATS, PACES, PRESENTER, ROLES, TONES, Character


class CharacterError(ValueError):
    pass


def voice_catalog() -> dict[str, dict]:
    return {v["name"].lower(): v for v in load_toml("voices.toml")["voices"]}


def preset(fmt: str) -> dict:
    presets = load_toml("presets.toml")
    if fmt not in presets:
        raise CharacterError(f"Format inconnu « {fmt} ». Formats possibles : {', '.join(FORMATS)}.")
    return presets[fmt]


def load_characters_file(path: str | Path) -> list[dict]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = data.get("characters", [])
    if not isinstance(data, list):
        raise CharacterError("Le fichier de personnages doit contenir une liste (ou {\"characters\": [...]}).")
    return data


def resolve_characters(fmt: str, overrides: list[dict] | None = None) -> list[Character]:
    """Personnages du préréglage, éventuellement surchargés (champ par champ, par position)."""
    base = [dict(c) for c in preset(fmt)["characters"]]
    if overrides:
        merged = []
        for i, over in enumerate(overrides):
            entry = dict(base[i]) if i < len(base) else {}
            entry.update({k: v for k, v in over.items() if v not in (None, "")})
            merged.append(entry)
        base = merged
    chars = []
    for c in base:
        missing = [k for k in ("name", "role", "voice") if not c.get(k)]
        if missing:
            raise CharacterError(f"Personnage incomplet ({', '.join(missing)} manquant) : {c}")
        chars.append(Character.from_dict(c))
    validate_characters(chars, solo=(fmt == "conference"))
    # Le présentateur toujours en premier.
    chars.sort(key=lambda c: c.role != PRESENTER)
    return chars


def apply_revoice(current: list[Character], overrides: list[dict]) -> list[Character]:
    """Pour revoice : on change voix/ton/débit, les noms et rôles du script restent les mêmes."""
    by_name = {c.name: c for c in current}
    result = [Character(**c.__dict__) for c in current]
    for i, over in enumerate(overrides):
        name = over.get("name")
        target = None
        if name:
            if name not in by_name:
                raise CharacterError(f"« {name} » n'existe pas dans ce script "
                                     f"(personnages : {', '.join(by_name)}).")
            target = next(c for c in result if c.name == name)
        elif i < len(result):
            target = result[i]
        if target is None:
            continue
        for field in ("voice", "tone", "pace"):
            if over.get(field):
                setattr(target, field, str(over[field]).strip())
    validate_characters(result, solo=len(result) == 1)
    return result


def validate_characters(chars: list[Character], solo: bool = False) -> None:
    if solo:
        if len(chars) != 1:
            raise CharacterError("Le format conférence a un seul orateur.")
    elif not 2 <= len(chars) <= 3:
        raise CharacterError("Il faut 2 ou 3 personnages : 1 présentateur et 1 ou 2 intervenants.")
    presenters = [c for c in chars if c.role == PRESENTER]
    if len(presenters) != 1:
        raise CharacterError("Il faut exactement un personnage avec le rôle « presentateur ».")
    names = [c.name for c in chars]
    if len(set(names)) != len(names):
        raise CharacterError("Les noms des personnages doivent être différents.")
    catalog = voice_catalog()
    for c in chars:
        info = catalog.get(c.voice.lower())
        if not info:
            raise CharacterError(
                f"Voix « {c.voice} » inconnue pour {c.name}. Seules les voix prédéfinies sont "
                f"acceptées (voir : python -m podcast_engine voices).")
        c.voice = info["name"]
        if c.role not in ROLES:
            raise CharacterError(f"Rôle « {c.role} » inconnu. Rôles : {', '.join(ROLES)}.")
        if c.tone not in TONES:
            raise CharacterError(f"Ton « {c.tone} » inconnu. Tons : {', '.join(TONES)}.")
        if c.pace not in PACES:
            raise CharacterError(f"Débit « {c.pace} » inconnu. Débits : {', '.join(PACES)}.")
    voices = [c.voice for c in chars]
    if len(set(voices)) != len(voices):
        raise CharacterError("Chaque personnage doit avoir une voix différente.")
