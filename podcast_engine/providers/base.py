"""Interfaces des fournisseurs. Le reste du moteur ne dépend que de ces classes.

Pour changer de fournisseur (ex. Mistral Voxtral pour la voix), il suffit
d'implémenter l'interface concernée et de l'enregistrer dans factory.py.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from podcast_engine.costs import Usage
from podcast_engine.models import Source


@dataclass
class LLMRequest:
    task: str  # nom de l'étape : plan, dossier, script, adjust, verify...
    prompt: str
    system: str = ""
    model: str = ""
    json_schema: dict | None = None  # si fourni, la réponse est du JSON conforme
    thinking: str | None = None
    temperature: float | None = None
    # Données structurées utilisées uniquement par le fournisseur factice (--mock).
    hints: dict[str, Any] = field(default_factory=dict)


@dataclass
class LLMResult:
    text: str
    usage: Usage
    data: Any = None  # JSON décodé si json_schema


@dataclass
class SearchResult:
    answer: str
    sources: list[Source]
    queries: list[str]
    usage: Usage


@dataclass
class TTSTurn:
    speaker: str
    text: str  # déjà converti à la syntaxe du fournisseur (balises)
    style: str = ""


@dataclass
class TTSResult:
    pcm: bytes  # PCM 16 bits signé, little-endian, mono
    sample_rate: int
    usage: Usage


class LLMProvider(ABC):
    @abstractmethod
    def generate(self, req: LLMRequest) -> LLMResult: ...


class SearchProvider(ABC):
    @abstractmethod
    def search(self, question: str, guidance: str, model: str, thinking: str | None = None) -> SearchResult: ...


class TTSProvider(ABC):
    max_speakers_per_call: int = 2

    @abstractmethod
    def synthesize(self, turns: list[TTSTurn], voices: dict[str, str], model: str) -> TTSResult:
        """Synthétise une scène. `voices` associe chaque nom de personnage à une voix prédéfinie."""

    def list_voices(self) -> list[dict]:
        return []
