"""Implémentation Google Gemini (AI Studio ou Vertex AI) via le SDK google-genai."""

from __future__ import annotations

import io
from datetime import date
import json
import logging
import wave

from podcast_engine.config import Settings
from podcast_engine.costs import Usage
from podcast_engine.models import Source
from podcast_engine.providers.base import (
    LLMProvider,
    LLMRequest,
    LLMResult,
    SearchProvider,
    SearchResult,
    TTSProvider,
    TTSResult,
    TTSTurn,
)
from podcast_engine.retry import NonRetryableError, with_retries

log = logging.getLogger(__name__)


def make_client(settings: Settings):
    """Crée le client. Passer à Vertex AI = GEMINI_BACKEND=vertex, sans changer le code."""
    from google import genai

    if settings.backend == "vertex":
        if not settings.gcp_project:
            raise RuntimeError("GOOGLE_CLOUD_PROJECT est requis avec GEMINI_BACKEND=vertex.")
        return genai.Client(
            vertexai=True, project=settings.gcp_project, location=settings.gcp_location or "global"
        )
    if not settings.api_key:
        raise RuntimeError(
            "GEMINI_API_KEY est absente. Copiez .env.example en .env et renseignez la clé, "
            "ou utilisez --mock."
        )
    # Les réglages de voix (speech_config) n'existent que dans l'API v1beta.
    return genai.Client(api_key=settings.api_key, http_options={"api_version": "v1beta"})


def _usage(resp, search_queries: int = 0) -> Usage:
    meta = getattr(resp, "usage_metadata", None)
    if meta is None:
        return Usage(search_queries=search_queries)
    out = (meta.candidates_token_count or 0) + (meta.thoughts_token_count or 0)
    inp = (meta.prompt_token_count or 0) + (meta.tool_use_prompt_token_count or 0)
    return Usage(
        input_tokens=inp,
        output_tokens=out,
        thinking_tokens=meta.thoughts_token_count or 0,
        search_queries=search_queries,
    )


def _thinking(types, level: str | None):
    if not level:
        return None
    return types.ThinkingConfig(thinking_level=level.upper())


def _text(resp) -> str:
    try:
        text = resp.text
    except Exception:  # noqa: BLE001
        text = None
    if not text:
        reason = ""
        if getattr(resp, "candidates", None):
            reason = str(resp.candidates[0].finish_reason)
        raise RuntimeError(f"Réponse vide du modèle {reason}".strip())
    return text


class GeminiLLM(LLMProvider):
    def __init__(self, client):
        self.client = client

    def generate(self, req: LLMRequest) -> LLMResult:
        from google.genai import types

        config = types.GenerateContentConfig(
            system_instruction=req.system or None,
            temperature=req.temperature,
            thinking_config=_thinking(types, req.thinking),
        )
        if req.json_schema is not None:
            config.response_mime_type = "application/json"
            config.response_json_schema = req.json_schema

        def call():
            try:
                resp = self.client.models.generate_content(model=req.model, contents=req.prompt,
                                                           config=config)
            except Exception as exc:  # noqa: BLE001
                # Certains modèles refusent le réglage de réflexion : on réessaie sans.
                if getattr(exc, "code", None) == 400 and config.thinking_config and "think" in str(exc).lower():
                    log.warning("Réglage de réflexion refusé par %s, nouvel essai sans.", req.model)
                    config.thinking_config = None
                    resp = self.client.models.generate_content(model=req.model, contents=req.prompt,
                                                               config=config)
                else:
                    raise
            text = _text(resp)
            data = None
            if req.json_schema is not None:
                try:
                    data = json.loads(text)
                except json.JSONDecodeError as exc:
                    raise RuntimeError("JSON invalide renvoyé par le modèle") from exc
            return LLMResult(text=text, usage=_usage(resp), data=data)

        return with_retries(call, label=f"LLM ({req.task})")


class GeminiSearch(SearchProvider):
    """Recherche via l'outil Google Search intégré au modèle (grounding)."""

    def __init__(self, client):
        self.client = client

    def search(self, question: str, guidance: str, model: str, thinking: str | None = None) -> SearchResult:
        from google.genai import types

        config = types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            thinking_config=_thinking(types, thinking),
            system_instruction=guidance,
        )
        prompt = (
            f"Date du jour : {date.today().isoformat()}.\n"
            "Recherche sur le web puis réponds en français, de façon factuelle et précise, "
            "à la question suivante. Donne les chiffres avec leur date et leur source.\n\n"
            f"Question : {question}"
        )

        def call():
            resp = self.client.models.generate_content(model=model, contents=prompt, config=config)
            text = _text(resp)
            sources: list[Source] = []
            queries: list[str] = []
            cand = resp.candidates[0] if resp.candidates else None
            gm = getattr(cand, "grounding_metadata", None) if cand else None
            if gm is not None:
                queries = [q for q in (gm.web_search_queries or []) if q and q.strip()]
                for chunk in gm.grounding_chunks or []:
                    web = getattr(chunk, "web", None)
                    if web and web.uri:
                        sources.append(Source(id="", title=web.title or web.domain or "", url=web.uri))
            return SearchResult(answer=text, sources=sources, queries=queries,
                                usage=_usage(resp, search_queries=len(queries)))

        return with_retries(call, label="recherche")


class GeminiTTS(TTSProvider):
    max_speakers_per_call = 2

    def __init__(self, client, sample_rate: int = 24000, language_code: str | None = "fr-FR"):
        self.client = client
        self.sample_rate = sample_rate
        self.language_code = language_code

    def synthesize(self, turns: list[TTSTurn], voices: dict[str, str], model: str) -> TTSResult:
        from google.genai import types

        speakers = []
        for t in turns:
            if t.speaker not in speakers:
                speakers.append(t.speaker)
        if len(speakers) > self.max_speakers_per_call:
            raise NonRetryableError(f"Une requête TTS accepte au plus 2 voix ({len(speakers)} reçues).")

        def voice(name: str):
            return types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voices[name]))

        if len(speakers) == 1:
            speech = types.SpeechConfig(voice_config=voice(speakers[0]))
            parts = [types.Part(text=t.text, speech_metadata=types.SpeechMetadata(style=t.style or None))
                     for t in turns]
        else:
            speech = types.SpeechConfig(
                multi_speaker_voice_config=types.MultiSpeakerVoiceConfig(
                    speaker_voice_configs=[
                        types.SpeakerVoiceConfig(speaker=s, voice_config=voice(s)) for s in speakers
                    ]
                )
            )
            parts = [
                types.Part(text=t.text, speech_metadata=types.SpeechMetadata(speaker=t.speaker, style=t.style or None))
                for t in turns
            ]
        if self.language_code:
            speech.language_code = self.language_code
        config = types.GenerateContentConfig(response_modalities=["AUDIO"], speech_config=speech)
        contents = [types.Content(role="user", parts=parts)]

        def call():
            try:
                resp = self.client.models.generate_content(model=model, contents=contents, config=config)
            except Exception as exc:  # noqa: BLE001
                # Si le modèle refuse le code de langue, on réessaie sans (langue détectée).
                if getattr(exc, "code", None) == 400 and config.speech_config.language_code \
                        and "language" in str(exc).lower():
                    log.warning("Code de langue refusé par %s, nouvel essai sans.", model)
                    config.speech_config.language_code = None
                    self.language_code = None
                    resp = self.client.models.generate_content(model=model, contents=contents,
                                                               config=config)
                else:
                    raise
            data, mime = b"", ""
            for cand in resp.candidates or []:
                for part in (cand.content.parts if cand.content else None) or []:
                    if part.inline_data and part.inline_data.data:
                        data += part.inline_data.data
                        mime = part.inline_data.mime_type or mime
            if not data:
                raise RuntimeError("Aucun audio renvoyé")
            pcm, rate = decode_audio(data, mime, self.sample_rate)
            return TTSResult(pcm=pcm, sample_rate=rate, usage=_usage(resp))

        # 429 (quota par minute) : délais longs pour laisser la fenêtre d'une minute se libérer.
        return with_retries(call, label="TTS", attempts=6, base_delay=5.0, max_delay=60.0)


def decode_audio(data: bytes, mime: str, default_rate: int) -> tuple[bytes, int]:
    """Accepte du WAV (en-tête RIFF) ou du PCM brut (audio/L16;rate=24000)."""
    if data[:4] == b"RIFF":
        with wave.open(io.BytesIO(data)) as wf:
            if wf.getsampwidth() != 2 or wf.getnchannels() != 1:
                raise NonRetryableError("Format audio inattendu (attendu : PCM 16 bits mono).")
            return wf.readframes(wf.getnframes()), wf.getframerate()
    rate = default_rate
    for chunk in mime.split(";"):
        chunk = chunk.strip()
        if chunk.startswith("rate="):
            rate = int(chunk.split("=", 1)[1])
    return data, rate
