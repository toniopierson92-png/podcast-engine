"""Étape 5 : vérification de chaque affirmation factuelle du script contre le dossier."""

from __future__ import annotations

import logging
import re

from podcast_engine.models import Script
from podcast_engine.pipeline.dossier import dossier_for_prompt
from podcast_engine.providers.base import LLMProvider, LLMRequest

log = logging.getLogger(__name__)

VERIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "claims": {"type": "array", "items": {"type": "object", "properties": {
            "line_ref": {"type": "string"},
            "claim": {"type": "string"},
            "status": {"type": "string", "enum": ["supported", "corrected", "removed"]},
            "new_text": {"type": "string"},
            "note": {"type": "string"},
        }, "required": ["line_ref", "claim", "status"]}},
    },
    "required": ["claims"],
}

SYSTEM = (
    "Tu es vérificateur de faits. Pour chaque affirmation factuelle du script (fait, chiffre, "
    "date, citation, nom), tu vérifies qu'elle est soutenue par le dossier de fond. "
    "Les opinions des personnages, les questions et les relances ne sont pas des affirmations. "
    "status = supported si le dossier la soutient ; corrected si une correction s'appuyant sur le "
    "dossier est possible (donne alors la réplique entière corrigée dans new_text) ; removed si "
    "rien dans le dossier ne la soutient (donne dans new_text la réplique réécrite sans "
    "l'affirmation, ou une chaîne vide pour supprimer la réplique). Garde le style oral. "
    "Si une affirmation reprend une idée reçue que le dossier présente comme fausse ou discutée, "
    "elle n'est PAS soutenue : corrige-la d'après le dossier."
)


def _numbered(script: Script) -> str:
    rows = []
    for s in script.scenes:
        for i, line in enumerate(s.lines):
            rows.append(f"[{s.id}:{i}] {line.speaker} : {line.text}")
    return "\n".join(rows)


def looks_factual(script: Script) -> bool:
    """Le script contient-il des faits vérifiables (chiffres, dates, noms propres) ?"""
    text = " ".join(l.text for sc in script.scenes for l in sc.lines)
    names = re.findall(r"(?<![.!?»:]\s)(?<!^)\b[A-ZÀ-Ý][a-zà-ÿ]{2,}", text)
    return bool(re.search(r"\d", text)) or len(names) >= 3


def verify_script(llm: LLMProvider, script: Script, dossier: dict, model: str,
                  thinking: str | None, tracker) -> tuple[Script, dict]:
    prompt = (
        "Vérifie le script ci-dessous. Chaque réplique est identifiée par [scène:index].\n\n"
        f"Script :\n{_numbered(script)}\n\nDossier de fond :\n{dossier_for_prompt(dossier)}"
    )
    claims: list[dict] = []
    for attempt in range(2):
        res = llm.generate(LLMRequest(task="verify", prompt=prompt, system=SYSTEM, model=model,
                                      json_schema=VERIFY_SCHEMA, thinking=thinking,
                                      hints={"script": script}))
        tracker.add("verify", model, res.usage)
        claims = res.data.get("claims", []) if isinstance(res.data, dict) else []
        if claims or not looks_factual(script):
            break
        # Liste vide alors que le script contient des dates et des noms : on redemande une fois.
        prompt += ("\n\nATTENTION : ta réponse précédente ne listait aucune affirmation, alors que le "
                   "script contient des dates, des chiffres et des noms. Liste CHAQUE affirmation "
                   "factuelle, même celles que le dossier soutient (status = supported).")
    script, report = apply_verification(script, claims)
    report["complete"] = bool(claims) or not looks_factual(script)
    if not report["complete"]:
        log.warning("Vérification incomplète : aucune affirmation contrôlée.")
    return script, report


def apply_verification(script: Script, claims: list[dict]) -> tuple[Script, dict]:
    scenes = {s.id: s for s in script.scenes}
    edits: dict[tuple[str, int], str] = {}
    counts = {"supported": 0, "corrected": 0, "removed": 0}
    details = []
    for c in claims:
        status = c.get("status")
        if status not in counts:
            continue
        counts[status] += 1
        ref = str(c.get("line_ref", "")).strip("[] ")
        try:
            sid, idx_s = ref.split(":")
            idx = int(idx_s)
            scene = scenes[sid]
            scene.lines[idx]  # noqa: B018 — vérifie que l'index existe
        except (ValueError, KeyError, IndexError):
            if status != "supported":
                details.append({"ref": ref, "status": status, "claim": c.get("claim"),
                                "applied": False, "note": "référence introuvable"})
            continue
        if status == "supported":
            continue
        new_text = (c.get("new_text") or "").strip()
        if status == "corrected" and not new_text:
            details.append({"ref": ref, "status": status, "claim": c.get("claim"), "applied": False,
                            "note": "correction sans texte"})
            continue
        edits[(sid, idx)] = new_text  # vide = suppression de la réplique
        details.append({"ref": ref, "status": status, "claim": c.get("claim"), "applied": True,
                        "note": c.get("note", "")})
    for scene in script.scenes:
        new_lines = []
        for i, line in enumerate(scene.lines):
            if (scene.id, i) in edits:
                if not edits[(scene.id, i)]:
                    continue
                line.text = edits[(scene.id, i)]
            new_lines.append(line)
        scene.lines = new_lines
    report = {
        "claims_checked": sum(counts.values()),
        "supported": counts["supported"],
        "corrected": counts["corrected"],
        "removed": counts["removed"],
        "details": details,
    }
    return script, report
