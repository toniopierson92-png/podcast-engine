"""Outils audio : WAV, silence, appels ffmpeg (normalisation -16 LUFS, MP3, ID3)."""

from __future__ import annotations

import json
import shutil
import subprocess
import wave
from pathlib import Path


def write_wav(path: Path, pcm: bytes, sample_rate: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)


def read_wav(path: Path) -> tuple[bytes, int]:
    with wave.open(str(path), "rb") as wf:
        return wf.readframes(wf.getnframes()), wf.getframerate()


def silence(seconds: float, sample_rate: int) -> bytes:
    return b"\x00\x00" * int(seconds * sample_rate)


def wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as wf:
        return wf.getnframes() / wf.getframerate()


def require_ffmpeg() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise RuntimeError("ffmpeg est introuvable. Installez-le (ex. « brew install ffmpeg » ou "
                           "« sudo apt install ffmpeg »).")
    return exe


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        check=True, capture_output=True, text=True)
    return float(json.loads(out.stdout)["format"]["duration"])


def find_jingle(assets_dir: Path, name: str) -> Path | None:
    for ext in (".mp3", ".wav", ".m4a", ".ogg"):
        p = assets_dir / f"{name}{ext}"
        if p.exists():
            return p
    return None


# Traitement de la voix avant normalisation, pensé pour gommer l'effet « voix de synthèse » :
# coupe des graves parasites, un peu de chaleur (bas-médiums), moins de dureté (aigus et sifflantes),
# compression douce pour un niveau régulier, comme une voix enregistrée en studio.
VOICE_FX = ",".join([
    "highpass=f=70",
    "equalizer=f=180:t=q:w=1:g=2",
    "equalizer=f=3200:t=q:w=1.4:g=-1.5",
    "equalizer=f=7000:t=q:w=2:g=-2",
    "deesser=i=0.4",
    "acompressor=threshold=-21dB:ratio=2.5:attack=15:release=220:makeup=2",
])


def master_mp3(*, voice_wav: Path, out_mp3: Path, title: str, intro: Path | None,
               outro: Path | None, sample_rate: int, bitrate: str = "128k",
               target_lufs: float = -16.0, extra_tags: dict[str, str] | None = None,
               voice_fx: str | None = VOICE_FX) -> dict:
    """Assemble jingles + voix, normalise à -16 LUFS (2 passes) et encode en MP3 avec ID3."""
    ffmpeg = require_ffmpeg()
    inputs: list[str] = []
    for p in (intro, voice_wav, outro):
        if p:
            inputs += ["-i", str(p)]
    n = len(inputs) // 2
    voice_idx = 1 if intro else 0
    chains = "".join(
        f"[{i}:a]aformat=sample_rates={sample_rate}:channel_layouts=mono"
        + (f",{voice_fx}" if voice_fx and i == voice_idx else "") + f"[a{i}];"
        for i in range(n))
    concat = "".join(f"[a{i}]" for i in range(n)) + f"concat=n={n}:v=0:a=1[cat]"
    loud = f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11"

    # Passe 1 : mesure.
    measure = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostats", *inputs, "-filter_complex",
         f"{chains}{concat};[cat]{loud}:print_format=json[out]", "-map", "[out]", "-f", "null", "-"],
        check=True, capture_output=True, text=True)
    stats = _parse_loudnorm(measure.stderr)
    second = loud
    if stats:
        second += (f":measured_I={stats['input_i']}:measured_TP={stats['input_tp']}"
                   f":measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}"
                   f":offset={stats['target_offset']}:linear=true")
    tags = {
        "title": title,
        "artist": "Podcast IA",
        "genre": "Podcast",
        "comment": "Contenu généré par intelligence artificielle",
        "description": "Contenu généré par intelligence artificielle",
    }
    tags.update(extra_tags or {})
    meta: list[str] = []
    for k, v in tags.items():
        meta += ["-metadata", f"{k}={v}"]
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [ffmpeg, "-hide_banner", "-nostats", "-y", *inputs, "-filter_complex",
         f"{chains}{concat};[cat]{second},aresample={sample_rate}[out]", "-map", "[out]",
         "-ac", "1", "-c:a", "libmp3lame", "-b:a", bitrate, "-id3v2_version", "3", *meta, str(out_mp3)],
        check=True, capture_output=True, text=True)
    return {"loudnorm_first_pass": stats, "target_lufs": target_lufs}


def _parse_loudnorm(stderr: str) -> dict | None:
    start = stderr.rfind("{")
    end = stderr.rfind("}")
    if start == -1 or end == -1:
        return None
    try:
        return json.loads(stderr[start:end + 1])
    except json.JSONDecodeError:
        return None
