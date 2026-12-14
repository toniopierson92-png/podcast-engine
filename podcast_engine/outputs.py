"""Fichiers de sortie d'un épisode : transcript.md, sources.json, report.json, script.json."""

from __future__ import annotations

import json
from pathlib import Path

from podcast_engine.models import Character, Script
from podcast_engine.text_utils import tags_to_transcript

SCENE_TITLES = {"intro": "Introduction", "dialogue": "Échange", "trio": "Table ronde",
                "monologue": "Chapitre", "conclusion": "Conclusion"}


def chapter_fallback(kind: str, number: int) -> str:
    """Titre de chapitre lisible quand le script n'en donne pas (jamais un terme interne)."""
    if kind in ("intro", "conclusion"):
        return SCENE_TITLES[kind]
    return f"Partie {number}"


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def transcript_md(script: Script, characters: list[Character]) -> str:
    out = [f"# {script.title}", "",
           "> Contenu généré par intelligence artificielle (recherche, écriture et voix).", "",
           "**Personnages** : " + ", ".join(f"{c.name} ({c.role}, voix {c.voice})" for c in characters), ""]
    for scene in script.scenes:
        if not scene.lines:
            continue
        out.append(f"## {SCENE_TITLES.get(scene.kind, scene.kind.capitalize())}"
                   + (f" — {scene.focus}" if scene.focus and scene.focus != scene.kind else ""))
        out.append("")
        for line in scene.lines:
            out.append(f"**{line.speaker}** : {tags_to_transcript(line.text)}")
            out.append("")
    return "\n".join(out).rstrip() + "\n"
