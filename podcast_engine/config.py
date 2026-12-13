"""Chargement de la configuration : .env, modèles, préréglages, voix, prix."""

from __future__ import annotations

import logging
import os
import tomllib
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"
STEPS = ("plan", "research", "dossier", "script", "verify", "tts")


@lru_cache(maxsize=None)
def load_toml(name: str) -> dict:
    with open(DATA_DIR / name, "rb") as fh:
        return tomllib.load(fh)


def load_dotenv_if_present() -> None:
    """Charge .env (répertoire courant) sans jamais afficher son contenu."""
    try:
        from dotenv import load_dotenv
    except ImportError:  # dépendance facultative en mode mock
        return
    load_dotenv(override=False)


@dataclass
class Settings:
    backend: str = "aistudio"  # "aistudio" ou "vertex"
    api_key: str | None = field(default=None, repr=False)  # jamais affichée
    gcp_project: str | None = None
    gcp_location: str | None = None
    models: dict[str, str] = field(default_factory=dict)
    thinking: dict[str, str] = field(default_factory=dict)
    tts_max_words_per_call: int = 550
    audio_tokens_per_second: int = 25
    sample_rate: int = 24000
    tts_language: str | None = "fr-FR"
    tts_requests_per_minute: float = 10
    voice_qualities: dict[str, str] = field(default_factory=dict)
    default_voice_quality: str = "standard"
    words_per_minute: int = 150
    cache_dir: Path = Path(".cache/podcast_engine")
    output_dir: Path = Path("output")
    assets_dir: Path = Path("assets")

    @classmethod
    def from_env(cls) -> "Settings":
        load_dotenv_if_present()
        cfg = load_toml("models.toml")
        models = dict(cfg["steps"])
        for step in STEPS:
            override = os.environ.get(f"PODCAST_MODEL_{step.upper()}")
            if override:
                models[step] = override.strip()
        tts = cfg.get("tts", {})
        settings = cls(
            backend=os.environ.get("GEMINI_BACKEND", "aistudio").strip().lower() or "aistudio",
            api_key=(os.environ.get("GEMINI_API_KEY") or "").strip() or None,
            gcp_project=os.environ.get("GOOGLE_CLOUD_PROJECT") or None,
            gcp_location=os.environ.get("GOOGLE_CLOUD_LOCATION") or None,
            models=models,
            thinking=dict(cfg.get("thinking", {})),
            tts_max_words_per_call=int(tts.get("max_words_per_call", 550)),
            audio_tokens_per_second=int(tts.get("audio_tokens_per_second", 25)),
            sample_rate=int(tts.get("sample_rate", 24000)),
            tts_language=tts.get("language_code") or None,
            tts_requests_per_minute=float(os.environ.get("PODCAST_TTS_RPM",
                                                         tts.get("requests_per_minute", 10))),
            voice_qualities={k: v for k, v in cfg.get("voice_quality", {}).items() if k != "default"},
            default_voice_quality=cfg.get("voice_quality", {}).get("default", "standard"),
            words_per_minute=int(os.environ.get("PODCAST_WORDS_PER_MINUTE", 150)),
            cache_dir=Path(os.environ.get("PODCAST_CACHE_DIR", ".cache/podcast_engine")),
            output_dir=Path(os.environ.get("PODCAST_OUTPUT_DIR", "output")),
            assets_dir=Path(os.environ.get("PODCAST_ASSETS_DIR", "assets")),
        )
        if settings.api_key:
            install_secret_filter(settings.api_key)
        return settings


class _SecretFilter(logging.Filter):
    """Masque la clé API dans tous les messages de log, par précaution."""

    def __init__(self, secret: str):
        super().__init__()
        self._secret = secret

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        if self._secret in msg:
            record.msg = msg.replace(self._secret, "***")
            record.args = ()
        return True


def install_secret_filter(secret: str) -> None:
    flt = _SecretFilter(secret)
    root = logging.getLogger()
    root.addFilter(flt)
    for handler in root.handlers:
        handler.addFilter(flt)


def tts_model_for(settings: "Settings", quality: str | None) -> str:
    """Modèle de voix selon la qualité choisie ; PODCAST_MODEL_TTS garde la priorité."""
    if os.environ.get("PODCAST_MODEL_TTS"):
        return settings.models["tts"]
    quality = quality or settings.default_voice_quality
    return settings.voice_qualities.get(quality, settings.models["tts"])


def redact(text: str, settings: Settings | None) -> str:
    if settings and settings.api_key and settings.api_key in text:
        return text.replace(settings.api_key, "***")
    return text
