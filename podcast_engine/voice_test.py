"""Test d'écoute à l'aveugle : le même dialogue d'environ 1 minute, rendu par plusieurs
réglages de voix. Les fichiers sont nommés A, B, C... au hasard ; la correspondance est
dans un fichier à part (cle.txt), à ouvrir seulement après avoir écouté."""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from podcast_engine.audio import VOICE_FX, master_mp3, silence, write_wav
from podcast_engine.characters import resolve_characters
from podcast_engine.config import Settings, tts_model_for
from podcast_engine.costs import Usage, model_price
from podcast_engine.models import Line, Scene
from podcast_engine.pipeline.voice import CHUNK_GAP_S, director_notes, plan_tts_calls, shared_limiter
from podcast_engine.text_utils import strip_tags

# Version « écrite » : ce que produisait le script avant (phrases longues, pas de réactions).
WRITTEN = [
    ("A", "Aujourd'hui, nous allons nous intéresser à une question que tout le monde s'est déjà posée : "
          "pourquoi le ciel est-il bleu alors que la lumière du Soleil est blanche ?"),
    ("B", "La réponse tient à un phénomène appelé diffusion de Rayleigh, qui désigne la manière dont les "
          "molécules de l'air dévient la lumière en fonction de sa longueur d'onde."),
    ("A", "Cela signifie donc que toutes les couleurs ne sont pas déviées de la même façon par l'atmosphère, "
          "si je comprends bien ce que tu expliques."),
    ("B", "Exactement, le bleu, dont la longueur d'onde est courte, est environ cinq fois plus diffusé que le "
          "rouge, ce qui explique qu'il nous parvienne de toutes les directions du ciel."),
    ("A", "Et pourtant, au coucher du soleil, le ciel devient orange et rouge, ce qui semble contradictoire "
          "avec ce que tu viens de dire."),
    ("B", "Au contraire, c'est la confirmation de cette théorie : le soir, la lumière traverse une épaisseur "
          "d'atmosphère beaucoup plus importante, si bien que le bleu est dispersé avant de nous atteindre."),
]

# Version « pour l'oreille », avec une indication de jeu par réplique (jamais lue).
ORAL = [
    ("A", "Une question que tout le monde s'est posée un jour. Pourquoi le ciel est bleu ?", "curieuse, enjouée"),
    ("B", "Alors que la lumière du Soleil est blanche, hein.", "amusé, complice"),
    ("A", "Voilà. Elle est blanche !", "faussement indignée"),
    ("B", "En fait, l'air trie les couleurs. Les petites molécules d'air dévient la lumière. "
          "Mais pas toutes les couleurs pareil.", "pédagogue, posé"),
    ("A", "Ah bon ?", "surprise"),
    ("B", "Le bleu est dévié à peu près cinq fois plus que le rouge. Du coup, il arrive de partout. "
          "Le ciel entier en est rempli.", "en insistant doucement"),
    ("A", "Attends. Et le soir, alors ? Le ciel devient orange.", "intriguée, un peu taquine"),
    ("B", "Justement ! Le soir, la lumière traverse beaucoup plus d'air. Le bleu se perd en route. "
          "Il ne reste que l'orange et le rouge.", "enthousiaste"),
    ("A", "Donc le coucher de soleil, c'est le même phénomène. Juste vu de côté.", "réfléchie"),
    ("B", "Exactement. Et sur Mars, c'est l'inverse : le ciel est rosé le jour, et bleuté le soir.", "malicieux"),
    ("A", "Non ! Sérieusement ?", "éclat de rire"),
    ("B", "Sérieusement. La poussière y trie les couleurs autrement.", "complice, calme"),
    ("A", "C'est beau, en fait.", "rêveuse, plus lente"),
]


@dataclass
class Variant:
    label: str
    model: str
    oral: bool  # texte pour l'oreille + indications de jeu + silences variés
    fx: bool  # traitement du son


def variants(settings: Settings) -> list[Variant]:
    lite = tts_model_for(settings, "standard")
    flash = tts_model_for(settings, "premium")
    return [
        Variant("voix actuelle, avant améliorations", lite, oral=False, fx=False),
        Variant("voix actuelle, améliorée (gratuit)", lite, oral=True, fx=True),
        Variant(f"modèle premium {flash}, amélioré", flash, oral=True, fx=True),
        Variant("Gemini 2.5 Flash TTS, amélioré", "gemini-2.5-flash-preview-tts", oral=True, fx=True),
    ]


def _scene(variant: Variant, names: dict[str, str]) -> Scene:
    if variant.oral:
        lines = [Line(names[s], t, d) for s, t, d in ORAL]
    else:
        lines = [Line(names[s], t) for s, t in WRITTEN]
    return Scene(id="test", kind="dialogue", speakers=list(names.values()), target_words=0, lines=lines)


def run_voice_test(tts, settings: Settings, out_dir: Path, *, fmt: str = "duo_complice",
                   only: list[int] | None = None, seed: int | None = None, progress=print) -> Path:
    characters = resolve_characters(fmt, None)[:2]
    names = {"A": characters[0].name, "B": characters[1].name}
    voices = {c.name: c.voice for c in characters}
    styles = director_notes(characters)
    limiter = shared_limiter(settings.tts_requests_per_minute if not getattr(tts, "is_mock", False) else 0)
    chosen = [v for i, v in enumerate(variants(settings)) if not only or i + 1 in only]
    letters = list("ABCDEFGH"[:len(chosen)])
    random.Random(seed).shuffle(letters)
    out_dir.mkdir(parents=True, exist_ok=True)
    key: list[str] = []
    total = 0.0
    for letter, v in sorted(zip(letters, chosen)):
        scene = _scene(v, names)
        calls = plan_tts_calls(scene, styles, 10_000)
        pcm, usage, rate = b"", Usage(), settings.sample_rate
        try:
            for i, call in enumerate(calls):
                limiter.wait()
                res = tts.synthesize(call.turns, voices, v.model)
                if i:
                    pcm += silence(CHUNK_GAP_S, res.sample_rate)
                pcm += res.pcm
                rate = res.sample_rate
                usage += res.usage
        except Exception as exc:  # noqa: BLE001
            progress(f"{letter} : échec ({type(exc).__name__}: {str(exc)[:160]})")
            key.append(f"{letter} = {v.label} ({v.model}) : ÉCHEC, {type(exc).__name__}")
            continue
        wav = out_dir / f"{letter}.wav"
        write_wav(wav, pcm, rate)
        master_mp3(voice_wav=wav, out_mp3=out_dir / f"Extrait {letter}.mp3", title=f"Extrait {letter}",
                   intro=None, outro=None, sample_rate=rate, voice_fx=VOICE_FX if v.fx else None)
        wav.unlink()
        try:
            pin, pout = model_price(v.model, date(2027, 1, 1))
        except Exception:  # noqa: BLE001
            pin = pout = 0.0
        cost = (usage.input_tokens * pin + usage.output_tokens * pout) / 1e6
        total += cost
        seconds = len(pcm) / 2 / rate
        per5 = cost / seconds * 300 if seconds else 0
        key.append(f"{letter} = {v.label} ({v.model}) : {seconds:.0f} s, {cost:.4f} $ "
                   f"(≈ {per5:.3f} $ de voix pour 5 min, prix 2027)")
        progress(f"extrait {letter} prêt")
    (out_dir / "cle.txt").write_text(
        "Ouvre ce fichier seulement après avoir écouté et classé les extraits.\n\n"
        + "\n".join(key) + f"\n\nCoût total du test : {total:.4f} $\n"
        + "Texte : l'extrait « avant » lit la version écrite d'avant ; les autres, la version pour l'oreille avec indications de jeu.\n",
        encoding="utf-8")
    words = sum(len(strip_tags(t).split()) for _, t, _ in ORAL)
    progress(f"{len(key)} extrait(s) dans {out_dir} ({words} mots). Coût : {total:.4f} $")
    return out_dir
