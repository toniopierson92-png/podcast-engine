"""Étape 6 : synthèse vocale scène par scène (2 voix max par appel), avec cache et reprise."""

from __future__ import annotations

import hashlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from podcast_engine.audio import read_wav, silence, write_wav
from podcast_engine.models import Character, Scene, Script
from podcast_engine.costs import Usage
from podcast_engine.providers.base import TTSProvider, TTSTurn
from podcast_engine.retry import RateLimiter
from podcast_engine.text_utils import count_words, strip_tags, tags_to_tts

# Consignes rédigées en français : une consigne en anglais pousse le modèle vers un accent
# ou des intonations anglaises.
TONE_STYLE = {
    "serieux": "sérieux et posé",
    "complice": "complice et chaleureux, avec le sourire dans la voix",
    "humoristique": "amusé et plein d'humour, léger",
    "chaleureux": "chaleureux et accueillant",
    "neutre": "neutre et clair",
    "passionne": "passionné et enthousiaste",
}
PACE_STYLE = {
    "pose": "débit lent et calme",
    "normal": "débit naturel de conversation",
    "dynamique": "débit vif et rythmé",
}
ROLE_STYLE = {
    "presentateur": "animateur de podcast",
    "expert": "expert invité",
    "sceptique": "invité sceptique",
    "temoin": "témoin qui raconte son expérience",
    "debutant_curieux": "invité curieux qui découvre le sujet",
    "chroniqueur": "chroniqueur",
}
SCENE_GAP_S = 0.8
CHUNK_GAP_S = 0.25
# Petites variations des silences entre deux morceaux : un écart toujours identique sonne mécanique.
CHUNK_GAPS_S = (0.22, 0.34, 0.27, 0.4, 0.3)


def style_for(character: Character) -> str:
    """Consigne de style (« note du réalisateur ») d'un personnage, identique pour toutes les scènes."""
    role = ROLE_STYLE.get(character.role, "invité de podcast")
    tone = TONE_STYLE.get(character.tone, character.tone)
    pace = PACE_STYLE.get(character.pace, character.pace)
    return f"{role} francophone, accent français naturel, {tone}, {pace}"


def line_style(base: str, direction: str) -> str:
    """Consigne d'une réplique : le style du personnage, précisé par l'indication de jeu du script."""
    direction = direction.strip().rstrip(".")
    return f"{base} ; ici : {direction}" if direction and base else (direction or base)


def director_notes(characters: list[Character]) -> dict[str, str]:
    return {c.name: style_for(c) for c in characters}


@dataclass
class TTSCall:
    scene_id: str
    turns: list[TTSTurn]


def plan_tts_calls(scene: Scene, styles: dict[str, str], max_words: int) -> list[TTSCall]:
    """Découpe une scène en appels TTS : jamais plus de 2 voix, jamais plus de `max_words` mots.

    Une scène à trois (« line_by_line ») est découpée en suites de répliques consécutives ne
    faisant intervenir que 2 voix : bien moins d'appels qu'une réplique par appel, ce qui
    compte avec la limite de requêtes par minute.
    """
    turns = [TTSTurn(speaker=l.speaker, text=tags_to_tts(l.text), style=line_style(styles.get(l.speaker, ""), l.direction))
             for l in scene.lines if strip_tags(l.text)]
    calls: list[TTSCall] = []
    current: list[TTSTurn] = []
    words = 0
    for t in turns:
        w = count_words(t.text)
        speakers = {x.speaker for x in current} | {t.speaker}
        if current and (words + w > max_words or len(speakers) > 2):
            calls.append(TTSCall(scene.id, current))
            current, words = [], 0
        current.append(t)
        words += w
    if current:
        calls.append(TTSCall(scene.id, current))
    return calls


def _signature(call: TTSCall, voices: dict[str, str], model: str) -> str:
    payload = {"model": model, "voices": {t.speaker: voices[t.speaker] for t in call.turns},
               "turns": [(t.speaker, t.text, t.style) for t in call.turns]}
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:32]


_LIMITERS: dict[float, RateLimiter] = {}
_LIMITERS_LOCK = threading.Lock()


def shared_limiter(requests_per_minute: float) -> RateLimiter:
    """Un limiteur commun à tous les épisodes du processus (le quota Google est par projet)."""
    with _LIMITERS_LOCK:
        if requests_per_minute not in _LIMITERS:
            _LIMITERS[requests_per_minute] = RateLimiter(requests_per_minute)
        return _LIMITERS[requests_per_minute]


class SceneSynthesisError(Exception):
    def __init__(self, failed: dict[str, str]):
        self.failed = failed
        super().__init__("Scènes en échec : " + ", ".join(failed))


def synthesize_script(tts: TTSProvider, script: Script, characters: list[Character], *, model: str,
                      max_words: int, sample_rate: int, cache_dir: Path, scenes_dir: Path, tracker,
                      progress, max_workers: int = 3, requests_per_minute: float = 0) -> list[Path]:
    """Génère un WAV par scène. Les morceaux déjà générés (cache) ne sont pas refaits :
    si une scène échoue, relancer la commande ne régénère qu'elle."""
    voices = {c.name: c.voice for c in characters}
    styles = director_notes(characters)
    cache_dir.mkdir(parents=True, exist_ok=True)
    scenes_dir.mkdir(parents=True, exist_ok=True)
    limiter = shared_limiter(requests_per_minute)

    def run_call(call: TTSCall) -> tuple[bytes, int]:
        sig = _signature(call, voices, model)
        cached = cache_dir / f"{sig}.wav"
        meta = cache_dir / f"{sig}.json"
        if cached.exists():
            if meta.exists():  # coût déjà payé, compté à part dans le rapport
                tracker.add("tts", model, Usage(**json.loads(meta.read_text())), reused=True)
            return read_wav(cached)
        if len({t.speaker for t in call.turns}) > tts.max_speakers_per_call:
            raise ValueError("plus de 2 voix dans un appel TTS")
        limiter.wait()
        res = tts.synthesize(call.turns, voices, model)
        tracker.add("tts", model, res.usage)
        write_wav(cached, res.pcm, res.sample_rate)
        meta.write_text(json.dumps(res.usage.__dict__))
        return res.pcm, res.sample_rate

    def run_scene(scene: Scene) -> Path:
        calls = plan_tts_calls(scene, styles, max_words)
        pcm = b""
        for i, call in enumerate(calls):
            chunk, rate = run_call(call)
            if rate != sample_rate:
                raise RuntimeError(f"fréquence inattendue ({rate} Hz)")
            if i:
                pcm += silence(CHUNK_GAPS_S[(i + len(scene.id)) % len(CHUNK_GAPS_S)], sample_rate)
            pcm += chunk
        out = scenes_dir / f"{scene.id}.wav"
        write_wav(out, pcm, sample_rate)
        progress.info(f"voix : scène {scene.id} ({scene.kind}, {len(calls)} appel(s)) prête")
        return out

    scenes = [s for s in script.scenes if s.lines]
    failed: dict[str, str] = {}
    results: dict[str, Path] = {}
    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futures = {s.id: pool.submit(run_scene, s) for s in scenes}
        for sid, fut in futures.items():
            try:
                results[sid] = fut.result()
            except Exception as exc:  # noqa: BLE001
                failed[sid] = f"{type(exc).__name__}: {exc}"
                progress.warn(f"voix : scène {sid} en échec ({type(exc).__name__})")
    if failed:
        raise SceneSynthesisError(failed)
    return [results[s.id] for s in scenes]


def join_scenes(paths: list[Path], out: Path, sample_rate: int) -> list[tuple[float, float]]:
    """Assemble les scènes et renvoie (début, fin) de chacune, en secondes, dans le fichier voix."""
    pcm = b""
    bounds: list[tuple[float, float]] = []
    for i, p in enumerate(paths):
        data, rate = read_wav(p)
        if rate != sample_rate:
            raise RuntimeError(f"{p.name} : fréquence inattendue ({rate} Hz)")
        if i:
            pcm += silence(SCENE_GAP_S, sample_rate)
        start = len(pcm) / 2 / sample_rate
        pcm += data
        bounds.append((start, len(pcm) / 2 / sample_rate))
    write_wav(out, pcm, sample_rate)
    return bounds
