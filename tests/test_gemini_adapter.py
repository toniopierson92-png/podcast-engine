"""Adaptateur Gemini testé sans réseau : construction des requêtes et lecture des réponses."""

import io
import wave

import pytest
from google.genai import types

from podcast_engine.providers.base import LLMRequest, TTSTurn
from podcast_engine.providers.gemini import GeminiLLM, GeminiSearch, GeminiTTS, decode_audio
from podcast_engine.retry import NonRetryableError


class FakeModels:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def generate_content(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        return self.response


class FakeClient:
    def __init__(self, response):
        self.models = FakeModels(response)


def _resp(parts, grounding=None, usage=None):
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=parts),
                                    grounding_metadata=grounding)],
        usage_metadata=usage or types.GenerateContentResponseUsageMetadata(
            prompt_token_count=100, candidates_token_count=50, thoughts_token_count=20),
    )


def _wav(seconds=0.1, rate=24000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(b"\x01\x00" * int(seconds * rate))
    return buf.getvalue()


def test_llm_json_and_usage():
    client = FakeClient(_resp([types.Part(text='{"ok": true}')]))
    res = GeminiLLM(client).generate(LLMRequest(task="plan", prompt="p", model="gemini-3.8-flash",
                                                json_schema={"type": "object"}, thinking="low"))
    assert res.data == {"ok": True}
    assert (res.usage.input_tokens, res.usage.output_tokens, res.usage.thinking_tokens) == (100, 70, 20)
    cfg = client.models.calls[0]["config"]
    assert cfg.response_mime_type == "application/json"
    assert cfg.thinking_config.thinking_level == types.ThinkingLevel.LOW


def test_search_reads_sources_and_counts_queries():
    gm = types.GroundingMetadata(
        web_search_queries=["ciel bleu diffusion rayleigh", "", "couleur du ciel"],
        grounding_chunks=[types.GroundingChunk(web=types.GroundingChunkWeb(uri="https://a.org", title="a.org")),
                          types.GroundingChunk(web=types.GroundingChunkWeb(uri="https://b.fr", title="b.fr"))])
    client = FakeClient(_resp([types.Part(text="Réponse")], grounding=gm))
    res = GeminiSearch(client).search("Pourquoi ?", "consignes", "gemini-3.5-flash-lite")
    assert [s.url for s in res.sources] == ["https://a.org", "https://b.fr"]
    assert res.usage.search_queries == 2  # requête vide non comptée
    cfg = client.models.calls[0]["config"]
    assert cfg.tools[0].google_search is not None
    assert cfg.system_instruction == "consignes"


def test_tts_multi_speaker_request():
    audio = types.Part(inline_data=types.Blob(data=_wav(), mime_type="audio/wav"))
    client = FakeClient(_resp([audio]))
    turns = [TTSTurn("Camille", "Bonjour <laugh>", "French podcast host"), TTSTurn("Hugo", "Salut", "x")]
    res = GeminiTTS(client).synthesize(turns, {"Camille": "Kore", "Hugo": "Puck"}, "gemini-3.8-flash-lite-tts")
    assert res.sample_rate == 24000 and len(res.pcm) == 2 * 2400
    call = client.models.calls[0]
    cfg = call["config"]
    assert cfg.response_modalities == ["AUDIO"]
    svc = cfg.speech_config.multi_speaker_voice_config.speaker_voice_configs
    assert [(s.speaker, s.voice_config.prebuilt_voice_config.voice_name) for s in svc] == \
        [("Camille", "Kore"), ("Hugo", "Puck")]
    assert cfg.speech_config.language_code == "fr-FR"
    parts = call["contents"][0].parts
    assert parts[0].speech_metadata.speaker == "Camille"
    assert parts[0].speech_metadata.style == "French podcast host"


def test_tts_single_speaker_uses_voice_config():
    audio = types.Part(inline_data=types.Blob(data=b"\x00\x00" * 10, mime_type="audio/L16;codec=pcm;rate=24000"))
    client = FakeClient(_resp([audio]))
    res = GeminiTTS(client).synthesize([TTSTurn("Camille", "Bonjour")], {"Camille": "Kore"}, "m")
    cfg = client.models.calls[0]["config"]
    assert cfg.speech_config.voice_config.prebuilt_voice_config.voice_name == "Kore"
    assert cfg.speech_config.multi_speaker_voice_config is None
    assert len(res.pcm) == 20


def test_tts_refuses_three_voices():
    client = FakeClient(_resp([]))
    turns = [TTSTurn("A", "1"), TTSTurn("B", "2"), TTSTurn("C", "3")]
    with pytest.raises(NonRetryableError):
        GeminiTTS(client).synthesize(turns, {"A": "Kore", "B": "Puck", "C": "Orus"}, "m")
    assert client.models.calls == []


def test_decode_audio_raw_pcm_rate():
    pcm, rate = decode_audio(b"\x00\x00" * 4, "audio/L16;rate=16000", 24000)
    assert rate == 16000 and len(pcm) == 8


def test_tts_retries_without_language_code_if_refused():
    from google.genai import errors

    audio = types.Part(inline_data=types.Blob(data=_wav(), mime_type="audio/wav"))
    client = FakeClient(_resp([audio]))
    real = client.models.generate_content
    state = {"n": 0}

    def flaky(**kw):
        state["n"] += 1
        if state["n"] == 1:
            raise errors.ClientError(400, {"error": {"message": "language_code not supported"}})
        return real(**kw)

    client.models.generate_content = flaky
    tts = GeminiTTS(client)
    tts.synthesize([TTSTurn("A", "Bonjour")], {"A": "Kore"}, "m")
    assert client.models.calls[0]["config"].speech_config.language_code is None
    assert tts.language_code is None
