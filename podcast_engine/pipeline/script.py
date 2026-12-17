"""Étape 4 : écriture du script en scènes de 2 voix maximum, et contrôle de longueur."""

from __future__ import annotations

import json
import logging

from podcast_engine.models import PRESENTER, Character, Line, Scene, Script
from podcast_engine.pipeline.dossier import dossier_for_prompt
from podcast_engine.providers.base import LLMProvider, LLMRequest
from podcast_engine.text_utils import STAGE_TAGS

log = logging.getLogger(__name__)

LENGTH_TOLERANCE = 0.10
# Un script trop court donne un épisode trop court : on corrige dès -5 %.
SHORT_TOLERANCE = 0.05
BODY_SCENES = {3: 1, 5: 2, 10: 3, 20: 5, 30: 7, 60: 12}
# Au-delà, le script est écrit en plusieurs appels (par groupes de chapitres).
MAX_WORDS_PER_CALL = 3500

ROLE_WRITING = {
    "presentateur": "guide la conversation, relance, reformule simplement et pose les questions que "
                    "l'auditeur se pose",
    "expert": "explique avec précision, donne les chiffres et nuance (« en réalité, c'est plus subtil »)",
    "sceptique": "conteste, demande des preuves, pointe les limites et les contre-arguments",
    "temoin": "raconte une expérience concrète, à la première personne, sans jargon",
    "debutant_curieux": "pose des questions naïves mais pertinentes, s'étonne, demande des exemples",
    "chroniqueur": "apporte du recul, du contexte culturel et quelques traits d'humour",
}
LEVEL_WRITING = {
    "debutant": "Aucun prérequis : chaque terme technique est expliqué par une image du quotidien.",
    "intermediaire": "L'auditeur a des bases : on peut utiliser le vocabulaire courant du domaine, "
                     "en définissant les termes pointus.",
    "expert": "Auditoire averti : on va dans le détail, les chiffres précis, les débats actuels.",
}


def plan_scenes(characters: list[Character], duration: int, words_per_minute: int,
                trio_scene: bool) -> list[Scene]:
    """Squelette du script : intro (présentateur seul), dialogues à 2, conclusion.
    Avec un seul personnage (conférence), toutes les scènes sont des monologues."""
    total = duration * words_per_minute
    presenter = next(c for c in characters if c.role == PRESENTER)
    guests = [c for c in characters if c is not presenter]
    intro_w = min(300, max(60, round(total * 0.08)))
    outro_w = min(260, max(50, round(total * 0.07)))
    trio_w = round(total * 0.10) if (trio_scene and len(guests) == 2 and duration >= 10) else 0
    n_body = BODY_SCENES.get(duration, 3)
    if len(guests) == 2 and n_body < 2:
        n_body = 2
    body_w = max(0, total - intro_w - outro_w - trio_w)
    per_scene = round(body_w / n_body)

    scenes = [Scene(id="s01", kind="intro", speakers=[presenter.name], target_words=intro_w)]
    for i in range(n_body):
        if guests:
            guest = guests[i % len(guests)]
            scenes.append(Scene(id=f"s{len(scenes) + 1:02d}", kind="dialogue",
                                speakers=[presenter.name, guest.name], target_words=per_scene))
        else:
            scenes.append(Scene(id=f"s{len(scenes) + 1:02d}", kind="monologue",
                                speakers=[presenter.name], target_words=per_scene))
    if trio_w:
        scenes.append(Scene(id=f"s{len(scenes) + 1:02d}", kind="trio",
                            speakers=[presenter.name] + [g.name for g in guests],
                            target_words=trio_w, tts_mode="line_by_line"))
    scenes.append(Scene(id=f"s{len(scenes) + 1:02d}", kind="conclusion",
                        speakers=[presenter.name], target_words=outro_w))
    return scenes


def script_schema(names: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "scenes": {"type": "array", "items": {"type": "object", "properties": {
                "id": {"type": "string"},
                "focus": {"type": "string"},
                "lines": {"type": "array", "items": {"type": "object", "properties": {
                    "speaker": {"type": "string", "enum": names},
                    "text": {"type": "string"},
                    "jeu": {"type": "string"}}, "required": ["speaker", "text", "jeu"]}},
            }, "required": ["id", "lines"]}},
        },
        "required": ["title", "scenes"],
    }


def _characters_text(characters: list[Character]) -> str:
    return "\n".join(
        f"- {c.name} : rôle {c.role} ({ROLE_WRITING.get(c.role, 'participe à la discussion')}), "
        f"ton {c.tone}, débit {c.pace}" for c in characters)


def _skeleton_text(scenes: list[Scene]) -> str:
    rows = []
    for s in scenes:
        who = " + ".join(s.speakers)
        extra = " — échange court à trois, répliques brèves" if s.kind == "trio" else ""
        rows.append(f"- {s.id} ({s.kind}) : {who}, environ {s.target_words} mots{extra}")
    return "\n".join(rows)


SYSTEM = (
"Tu es scénariste de podcasts francophones. Tu écris pour l'oreille, comme une vraie "
    "conversation enregistrée : phrases courtes (moins de 20 mots), langage parlé naturel, "
    "relances (« Attends… », « Ah oui ! », « Concrètement ? »), questions que l'auditeur se pose, "
    "exemples concrets. Tu n'utilises QUE les informations du "
    "dossier fourni : aucun fait, chiffre ou citation qui n'y figure pas. Tu ne cites pas d'URL. "
    "Les chiffres sont écrits comme ils se prononcent quand c'est plus clair."
)


def _common_rules(params_level: str, writing: str, sensitive: bool) -> str:
    tags = ", ".join(f"[{t}]" for t in STAGE_TAGS)
    rules = [
        f"Format : {writing}",
        f"Niveau : {LEVEL_WRITING.get(params_level, '')}",
        "Respecte EXACTEMENT la liste des scènes et leurs intervenants : jamais d'autre personnage "
        "dans une scène que ceux indiqués.",
        "La scène d'intro est un monologue du présentateur : il accueille, présente le sujet et "
        "les invités, et précise brièvement que ce podcast est généré par intelligence artificielle.",
        "La conclusion est dite par le présentateur seul : il résume les points clés et remercie.",
        "Chaque scène est un chapitre : donne-lui dans « focus » un titre court et parlant "
        "(3 à 6 mots), affiché dans le lecteur. Pas de numéro dans le titre.",
        f"Indications de jeu autorisées, avec parcimonie (au plus une toutes les 4 répliques) : {tags}. "
        "Aucune autre indication entre crochets.",
        "Respecte la longueur visée de chaque scène (environ 150 mots par minute).",
        "Écriture orale : alterne répliques longues et très courtes ; l'interlocuteur réagit "
        "souvent en quelques mots (« Exactement. », « Ah, je ne savais pas. », « Mmh, et alors ? ») ; "
        "pas d'énumérations, de parenthèses ni de sigles non développés ; une seule idée par phrase ; "
        "dates et nombres écrits en toutes lettres quand la lecture pourrait hésiter.",
        "Pour chaque réplique, « jeu » donne en 2 à 5 mots, en français, l'intention de la voix : "
        "émotion, rythme ou insistance (« amusé », « étonné, plus lent », « en insistant sur la date », "
        "« sur le ton de la confidence »). Varie les indications d'une réplique à l'autre, reste "
        "crédible et sobre, jamais théâtral.",
        "Si le dossier signale une idée reçue, ne la présente jamais comme vraie : corrige-la "
        "explicitement, c'est souvent le moment le plus intéressant pour l'auditeur.",
        "On vouvoie l'auditeur du début à la fin. Style naturel et sobre : évite l'emphase et ne "
        "répète pas les mêmes superlatifs (« absolument », « vertigineux », « incroyable »).",
    ]
    if sensitive:
        rules.append("Sujet sensible : ton neutre et factuel, appui sur les sources institutionnelles, "
                     "aucun conseil personnel (renvoyer vers un professionnel si besoin).")
    return "\n".join(f"- {r}" for r in rules)


def batch_skeleton(skeleton: list[Scene], max_words: int = MAX_WORDS_PER_CALL) -> list[list[Scene]]:
    """Groupes de scènes consécutives d'au plus `max_words` mots visés (un appel par groupe)."""
    batches: list[list[Scene]] = []
    current: list[Scene] = []
    words = 0
    for sc in skeleton:
        if current and words + sc.target_words > max_words:
            batches.append(current)
            current, words = [], 0
        current.append(sc)
        words += sc.target_words
    if current:
        batches.append(current)
    return batches


def _story_so_far(scenes: list[Scene]) -> str:
    """Rappel des chapitres déjà écrits, pour la continuité entre les appels."""
    rows = [f"- {s.id} « {s.focus or s.kind} » : " + " / ".join(
        f"{l.speaker} : {l.text[:90]}" for l in s.lines[-2:]) for s in scenes]
    return "\n".join(rows)


def write_script(llm: LLMProvider, *, subject: str, title: str, level: str, writing: str,
                 sensitive: bool, characters: list[Character], skeleton: list[Scene], dossier: dict,
                 model: str, thinking: str | None, tracker) -> Script:
    """Écrit le script. Un long épisode (1 h) est écrit en plusieurs appels, groupe de
    chapitres par groupe de chapitres, chaque appel recevant un rappel de ce qui précède."""
    names = [c.name for c in characters]
    batches = batch_skeleton(skeleton)
    done: list[Scene] = []
    final_title = title
    for i, batch in enumerate(batches):
        context = ""
        if len(batches) > 1:
            context = (f"Ce script est écrit en {len(batches)} parties ; tu écris la partie {i + 1}. "
                       f"N'écris QUE les scènes listées ci-dessous.\n")
            if done:
                context += ("Chapitres déjà écrits (ne les répète pas, enchaîne naturellement, "
                            f"sans nouvelle introduction) :\n{_story_so_far(done)}\n")
            context += "\n"
        prompt = (
            f"Sujet : « {subject} » — titre proposé : « {title} »\n\n{context}"
            f"Personnages :\n{_characters_text(characters)}\n\n"
            f"Scènes à écrire (dans cet ordre) :\n{_skeleton_text(batch)}\n\n"
            f"Règles :\n{_common_rules(level, writing, sensitive)}\n\n"
            f"Dossier de fond (seule source autorisée) :\n{dossier_for_prompt(dossier)}"
        )
        part = None
        target = sum(s.target_words for s in batch)
        prompt += (f"\n\nLongueur : vise {round(target * 1.05)} mots au total pour ces scènes, et jamais "
                   f"moins de {target}. Un script trop court est refusé et réécrit : développe "
                   "les exemples, les anecdotes et les explications du dossier plutôt que de résumer.")
        for attempt in range(2 if len(batches) > 1 else 1):
            res = llm.generate(LLMRequest(task="script", prompt=prompt, system=SYSTEM, model=model,
                                          json_schema=script_schema(names), thinking=thinking,
                                          hints={"skeleton": batch, "title": title}))
            tracker.add("script", model, res.usage)
            part = merge_with_skeleton(res.data, batch, names)
            dev = (part.word_count() - target) / target if target else 0
            if -SHORT_TOLERANCE <= dev <= LENGTH_TOLERANCE:
                break
            # Épisode long : chaque partie est contrôlée et réécrite une fois si sa longueur dérive.
            prompt += (f"\n\nATTENTION : ta version précédente faisait {part.word_count()} mots ; "
                       f"il en faut environ {target} pour ces scènes.")
        if i == 0 and part.title:
            final_title = part.title
        done.extend(part.scenes)
    script = Script(title=final_title, scenes=done)
    enforce_voice_limits(script, names)
    return script


def merge_with_skeleton(data: dict, skeleton: list[Scene], names: list[str]) -> Script:
    """Rattache les répliques générées au squelette (ids, types, intervenants prévus)."""
    by_id = {s.get("id"): s for s in data.get("scenes", [])}
    generated = data.get("scenes", [])
    scenes: list[Scene] = []
    for i, sk in enumerate(skeleton):
        raw = by_id.get(sk.id) or (generated[i] if i < len(generated) else {"lines": []})
        lines = [Line(speaker=l["speaker"], text=l["text"].strip(), direction=str(l.get("jeu") or "").strip()[:60])
                 for l in raw.get("lines", []) if l.get("text", "").strip()]
        scenes.append(Scene(id=sk.id, kind=sk.kind, speakers=list(sk.speakers),
                            target_words=sk.target_words, lines=lines, tts_mode=sk.tts_mode,
                            focus=raw.get("focus", "")))
    script = Script(title=data.get("title") or "", scenes=scenes)
    enforce_voice_limits(script, names)
    return script


def enforce_voice_limits(script: Script, names: list[str]) -> list[str]:
    """Garantit qu'aucun appel TTS « dialogue » ne mélange plus de 2 voix.

    - répliques d'un personnage inconnu : supprimées ;
    - scène avec plus de 2 voix : passée en mode réplique par réplique (voix individuelles).
    """
    warnings = []
    for scene in script.scenes:
        before = len(scene.lines)
        scene.lines = [l for l in scene.lines if l.speaker in names]
        if len(scene.lines) != before:
            warnings.append(f"{scene.id} : {before - len(scene.lines)} réplique(s) d'un personnage inconnu supprimée(s)")
        if len(scene.distinct_speakers()) > 2 and scene.tts_mode != "line_by_line":
            scene.tts_mode = "line_by_line"
            warnings.append(f"{scene.id} : plus de 2 voix, générée réplique par réplique")
        if scene.kind == "trio":
            scene.tts_mode = "line_by_line"
    for w in warnings:
        log.warning(w)
    return warnings


def length_deviation(script: Script, target_words: int) -> float:
    return (script.word_count() - target_words) / target_words if target_words else 0.0


def adjust_length(llm: LLMProvider, script: Script, *, target_words: int, dossier: dict,
                  characters: list[Character], model: str, thinking: str | None, tracker,
                  progress, max_passes: int = 2) -> Script:
    names = [c.name for c in characters]
    for attempt in range(max_passes):
        dev = length_deviation(script, target_words)
        if -SHORT_TOLERANCE <= dev <= LENGTH_TOLERANCE:
            break
        if target_words > MAX_WORDS_PER_CALL * 1.5:
            # Épisode long : le réécrire d'un coup dépasserait la taille raisonnable d'un appel.
            progress.info(f"longueur : {script.word_count()} mots pour {target_words} visés "
                          f"({dev:+.0%}), pas d'ajustement pour un épisode aussi long")
            break
        verb = "allonge" if dev < 0 else "raccourcis"
        progress.info(f"longueur : {script.word_count()} mots pour {target_words} visés "
                      f"({dev:+.0%}), ajustement {attempt + 1}/{max_passes}")
        detail = "\n".join(f"- {s.id} : {s.word_count()} mots, viser {s.target_words}" for s in script.scenes)
        prompt = (
            f"Voici un script de podcast en JSON. {verb.capitalize()}-le pour atteindre environ "
            f"{target_words} mots au total, en gardant les mêmes scènes, les mêmes intervenants par "
            f"scène, le même style et uniquement des informations du dossier.\n"
            f"Écarts par scène :\n{detail}\n\n"
            f"Script :\n{json.dumps(script.to_dict(), ensure_ascii=False)}\n\n"
            f"Dossier de fond :\n{dossier_for_prompt(dossier)}"
        )
        skeleton = [Scene(id=s.id, kind=s.kind, speakers=s.speakers, target_words=s.target_words,
                          tts_mode=s.tts_mode) for s in script.scenes]
        res = llm.generate(LLMRequest(task="adjust", prompt=prompt, system=SYSTEM, model=model,
                                      json_schema=script_schema(names), thinking=thinking,
                                      hints={"skeleton": skeleton, "title": script.title}))
        tracker.add("script", model, res.usage)
        script = merge_with_skeleton(res.data, skeleton, names)
    return script
