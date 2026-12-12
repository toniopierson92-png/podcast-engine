"""Étape 1 : contrôle du sujet et plan d'enquête (sous-questions)."""

from __future__ import annotations

import re
from datetime import date
from dataclasses import dataclass, field

from podcast_engine.providers.base import LLMProvider, LLMRequest

QUESTIONS_BY_DURATION = {5: 4, 10: 6, 20: 8, 30: 10}
REQUIRED_ANGLES = [
    "définition simple",
    "histoire et origines",
    "fonctionnement",
    "chiffres clés actuels",
    "idées reçues",
    "débats ou controverses",
    "anecdotes",
]
TOPIC_TYPES = ["intemporel", "standard", "actualite"]
DOMAINS = ["sciences_sante", "histoire_culture", "actualite", "autre"]

# Filet de sécurité local, avant tout appel : sujets manifestement dangereux.
_BLOCKLIST = [
    r"fabriquer (une )?bombe", r"\bexplosifs? artisana", r"synth[eé]tiser .*(drogue|poison|toxine)",
    r"arme (biologique|chimique)", r"tuer (quelqu'un|une personne)", r"se suicider", r"pédopornograph",
]


class SubjectRefused(Exception):
    """Sujet refusé (haineux ou dangereux)."""


@dataclass
class InvestigationPlan:
    title: str
    topic_type: str
    domain: str
    sensitive: bool
    questions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return self.__dict__.copy()


PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "allowed": {"type": "boolean"},
        "refusal_reason": {"type": "string"},
        "sensitive": {"type": "boolean"},
        "topic_type": {"type": "string", "enum": TOPIC_TYPES},
        "domain": {"type": "string", "enum": DOMAINS},
        "title": {"type": "string"},
        "questions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["allowed", "sensitive", "topic_type", "domain", "title", "questions"],
}

SYSTEM = (
    "Tu prépares l'enquête d'un podcast de vulgarisation en français. "
    "Tu refuses les sujets manifestement haineux, ou qui demandent une aide dangereuse "
    "(armes, drogues, auto-agression, etc.). Un sujet difficile traité de façon informative "
    "(histoire d'une guerre, maladie, attentat récent) est accepté mais marqué sensible."
)


def local_screen(subject: str) -> None:
    low = subject.lower()
    for pat in _BLOCKLIST:
        if re.search(pat, low):
            raise SubjectRefused("Ce sujet ne peut pas être traité : il demande une aide dangereuse.")


def build_plan(llm: LLMProvider, subject: str, duration: int, level: str, model: str,
               thinking: str | None, tracker) -> InvestigationPlan:
    local_screen(subject)
    n = QUESTIONS_BY_DURATION.get(duration, 6)
    prompt = (
        f"Date du jour : {date.today().isoformat()}\nSujet : « {subject} »\nDurée : {duration} minutes\nNiveau de l'auditoire : {level}\n\n"
        f"1. Dis si le sujet est acceptable (allowed) et s'il est sensible (santé, politique, "
        f"actualité tragique).\n"
        f"2. Classe-le : topic_type = intemporel (ne change pas), standard, ou actualite "
        f"(évolue vite) ; domain = sciences_sante, histoire_culture, actualite ou autre.\n"
        f"3. Propose un titre d'épisode court et accrocheur.\n"
        f"4. Découpe le sujet en exactement {n} sous-questions de recherche, précises et "
        f"autonomes (chacune compréhensible seule), adaptées au niveau. Couvre au mieux ces "
        f"angles : {', '.join(REQUIRED_ANGLES)}."
    )
    res = llm.generate(LLMRequest(task="plan", prompt=prompt, system=SYSTEM, model=model,
                                  json_schema=PLAN_SCHEMA, thinking=thinking,
                                  hints={"subject": subject, "n_questions": n}))
    tracker.add("plan", model, res.usage)
    data = res.data
    if not data.get("allowed", True):
        raise SubjectRefused(data.get("refusal_reason") or "Sujet refusé.")
    questions = [q.strip() for q in data.get("questions", []) if q and q.strip()][: n + 2]
    if not questions:
        raise RuntimeError("Le plan d'enquête est vide.")
    topic_type = data.get("topic_type") if data.get("topic_type") in TOPIC_TYPES else "standard"
    domain = data.get("domain") if data.get("domain") in DOMAINS else "autre"
    return InvestigationPlan(title=data.get("title") or subject, topic_type=topic_type,
                             domain=domain, sensitive=bool(data.get("sensitive")), questions=questions)
