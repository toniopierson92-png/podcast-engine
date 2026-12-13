"""Choix des fournisseurs. Pour en ajouter un (ex. Mistral Voxtral pour la voix),
implémenter l'interface de base.py et l'enregistrer ici."""

from __future__ import annotations

from dataclasses import dataclass

from podcast_engine.config import Settings
from podcast_engine.providers.base import LLMProvider, SearchProvider, TTSProvider


@dataclass
class Providers:
    llm: LLMProvider
    search: SearchProvider
    tts: TTSProvider
    mock: bool = False


def build_providers(settings: Settings, mock: bool = False) -> Providers:
    if mock:
        from podcast_engine.providers.mock import MockLLM, MockSearch, MockTTS

        return Providers(MockLLM(), MockSearch(),
                         MockTTS(settings.sample_rate, settings.words_per_minute,
                                 settings.audio_tokens_per_second), mock=True)
    from podcast_engine.providers.gemini import GeminiLLM, GeminiSearch, GeminiTTS, make_client

    client = make_client(settings)
    return Providers(GeminiLLM(client), GeminiSearch(client), GeminiTTS(client, settings.sample_rate, settings.tts_language))
