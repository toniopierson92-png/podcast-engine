"""Structures de données du pipeline (sérialisables en JSON)."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

DURATIONS = (3, 5, 10, 20, 30, 60)
LEVELS = ("debutant", "intermediaire", "expert")
FORMATS = ("duo_complice", "interview_expert", "debat", "table_ronde", "conference")
ROLES = ("presentateur", "expert", "sceptique", "temoin", "debutant_curieux", "chroniqueur")
TONES = ("serieux", "complice", "humoristique", "chaleureux", "neutre", "passionne")
PACES = ("pose", "normal", "dynamique")
PRESENTER = "presentateur"
VOICE_QUALITIES = ("premium", "standard")
# Débit de parole selon le rythme choisi (mots par minute, base « normal » = 150).
PACE_FACTOR = {"pose": 0.9, "normal": 1.0, "dynamique": 1.1}


def effective_wpm(characters: list["Character"], base: int) -> int:
    """Mots par minute visés : moyenne des rythmes des personnages."""
    if not characters:
        return base
    factor = sum(PACE_FACTOR.get(c.pace, 1.0) for c in characters) / len(characters)
    return round(base * factor)


@dataclass
class Character:
    name: str
    role: str
    voice: str
    tone: str = "neutre"
    pace: str = "normal"

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "Character":
        return cls(
            name=str(d["name"]).strip(),
            role=str(d["role"]).strip(),
            voice=str(d["voice"]).strip(),
            tone=str(d.get("tone", "neutre")).strip(),
            pace=str(d.get("pace", "normal")).strip(),
        )


@dataclass
class EpisodeParams:
    subject: str
    duration_min: int
    level: str
    format: str
    characters: list[Character]
    voice_quality: str = "standard"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Source:
    id: str
    title: str
    url: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ResearchNote:
    question: str
    answer: str
    sources: list[Source]
    queries: list[str] = field(default_factory=list)


@dataclass
class Line:
    speaker: str
    text: str
    # Indication de jeu pour la voix (« étonné », « en insistant »…), jamais lue à voix haute.
    direction: str = ""


@dataclass
class Scene:
    id: str
    kind: str  # intro, dialogue, trio, conclusion
    speakers: list[str]
    target_words: int
    lines: list[Line] = field(default_factory=list)
    # "dialogue" : un seul appel TTS (2 voix max) ; "line_by_line" : une voix par réplique
    tts_mode: str = "dialogue"
    focus: str = ""

    def word_count(self) -> int:
        from podcast_engine.text_utils import count_words

        return sum(count_words(line.text) for line in self.lines)

    def distinct_speakers(self) -> list[str]:
        seen: list[str] = []
        for line in self.lines:
            if line.speaker not in seen:
                seen.append(line.speaker)
        return seen


@dataclass
class Script:
    title: str
    scenes: list[Scene]

    def word_count(self) -> int:
        return sum(s.word_count() for s in self.scenes)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Script":
        scenes = []
        for s in d["scenes"]:
            scenes.append(
                Scene(
                    id=s["id"],
                    kind=s.get("kind", "dialogue"),
                    speakers=list(s.get("speakers", [])),
                    target_words=int(s.get("target_words", 0)),
                    lines=[Line(speaker=l["speaker"], text=l["text"], direction=l.get("direction", "")) for l in s.get("lines", [])],
                    tts_mode=s.get("tts_mode", "dialogue"),
                    focus=s.get("focus", ""),
                )
            )
        return cls(title=d.get("title", ""), scenes=scenes)
