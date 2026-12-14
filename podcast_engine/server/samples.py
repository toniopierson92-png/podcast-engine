"""Extraits audio des voix (bouton « écouter » du choix des voix), générés une fois pour toutes."""

from __future__ import annotations

import subprocess
from pathlib import Path

from podcast_engine.audio import require_ffmpeg, write_wav
from podcast_engine.characters import voice_catalog
from podcast_engine.config import Settings, tts_model_for
from podcast_engine.pipeline.voice import shared_limiter
from podcast_engine.providers.base import TTSTurn

SAMPLE_TEXT = ("Bonjour, je suis {name}. Choisissez un sujet, et j'en fais un podcast "
               "rien que pour vous.")


def sample_path(root: Path, voice: str, quality: str) -> Path:
    return Path(root) / quality / f"{voice}.mp3"


def generate_samples(tts, settings: Settings, root: Path, quality: str = "standard",
                     only_missing: bool = True, progress=print) -> list[Path]:
    ffmpeg = require_ffmpeg()
    model = tts_model_for(settings, quality)
    limiter = shared_limiter(settings.tts_requests_per_minute if not getattr(tts, "is_mock", False) else 0)
    out = []
    for v in voice_catalog().values():
        name = v["name"]
        dest = sample_path(root, name, quality)
        if only_missing and dest.exists():
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        limiter.wait()
        res = tts.synthesize([TTSTurn("Voix", SAMPLE_TEXT.format(name=name), "voix naturelle et chaleureuse")],
                             {"Voix": name}, model)
        wav = dest.with_suffix(".wav")
        write_wav(wav, res.pcm, res.sample_rate)
        subprocess.run([ffmpeg, "-hide_banner", "-y", "-i", str(wav), "-af", "loudnorm=I=-16:TP=-1.5",
                        "-c:a", "libmp3lame", "-b:a", "96k", str(dest)], check=True, capture_output=True)
        wav.unlink()
        out.append(dest)
        progress(f"extrait prêt : {name}")
    return out
