"""Étape 1 : contrôle du sujet et plan d'enquête (sous-questions)."""

from __future__ import annotations

import re
from datetime import date
from dataclasses import dataclass, field

from podcast_engine.providers.base import LLMProvider, LLMRequest

QUESTIONS_BY_DURATION = {3: 2, 5: 3, 10: 5, 20: 7, 30: 9, 60: 12}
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


def category_ids() -> list[str]:
    from podcast_engine.config import load_toml

    return [c["id"] for c in load_toml("categories.toml")["categories"]]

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
    category: str = "autres"
    keyword: str = ""

    def to_dict(self) -> dict:
        return self.__dict__.copy()


def plan_schema() -> dict:
    schema = dict(_PLAN_SCHEMA)
    schema["properties"] = dict(_PLAN_SCHEMA["properties"])
    schema["properties"]["category"] = {"type": "string", "enum": category_ids()}
    return schema


_PLAN_SCHEMA = {
    "type": "object",
    "properties": {
        "allowed": {"type": "boolean"},
        "refusal_reason": {"type": "string"},
        "sensitive": {"type": "boolean"},
        "topic_type": {"type": "string", "enum": TOPIC_TYPES},
        "domain": {"type": "string", "enum": DOMAINS},
        "title": {"type": "string"},
        "questions": {"type": "array", "items": {"type": "string"}},
        "keyword": {"type": "string"},
    },
    "required": ["allowed", "sensitive", "topic_type", "domain", "title", "questions", "category",
                 "keyword"],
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
        f"3. Propose un titre d'épisode court et accrocheur, la catégorie qui convient le mieux "
        f"(category, « autres » si aucune ne convient) et un mot-clé de 1 ou 2 mots qui résume "
        f"le sujet, affiché en très grand sur la pochette (keyword, ex. « 1453 », « Ciel bleu »).\n"
        f"4. Découpe le sujet en exactement {n} sous-questions de recherche, précises et "
        f"autonomes (chacune compréhensible seule), adaptées au niveau. Couvre au mieux ces "
        f"angles : {', '.join(REQUIRED_ANGLES)}. La dernière sous-question porte TOUJOURS sur "
        f"les idées reçues et les erreurs fréquentes à propos du sujet (ce que beaucoup croient "
        f"à tort, et ce que disent réellement les historiens ou les scientifiques)."
    )
    res = llm.generate(LLMRequest(task="plan", prompt=prompt, system=SYSTEM, model=model,
                                  json_schema=plan_schema(), thinking=thinking,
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
    category = data.get("category") if data.get("category") in category_ids() else "autres"
    keyword = (data.get("keyword") or "").strip()[:24] or (data.get("title") or subject)[:24]
    return InvestigationPlan(title=data.get("title") or subject, topic_type=topic_type,
                             domain=domain, sensitive=bool(data.get("sensitive")), questions=questions,
                             category=category, keyword=keyword)


def classify_subject(llm: LLMProvider, subject: str, model: str) -> dict:
    """Détection rapide (pendant la saisie) de la catégorie, du mot-clé et des notions du sujet.
    Les notions servent à reconnaître un sujet déjà traité sous d'autres mots
    (« Pourquoi le ciel est bleu » et « La couleur du ciel »)."""
    schema = {"type": "object", "properties": {
        "category": {"type": "string", "enum": category_ids()},
        "keyword": {"type": "string"},
        "concepts": {"type": "array", "items": {"type": "string"}},
        "news": {"type": "boolean"}}, "required": ["category", "keyword", "concepts", "news"]}
    res = llm.generate(LLMRequest(
        task="classify", model=model, json_schema=schema, thinking="minimal",
        prompt=(f"Sujet de podcast : « {subject} ». Donne la catégorie la plus adaptée (« autres » si "
                f"aucune ne convient), un mot-clé de 1 ou 2 mots qui résume le sujet, 4 à 6 notions "
                f"centrales du sujet en un ou deux mots chacune (noms communs ou propres, au singulier, "
                f"ceux qu'on retrouverait dans un autre titre sur le même sujet), et news = true si "
                f"c'est un sujet d'actualité qui évolue de jour en jour."),
        hints={"subject": subject}))
    data = res.data or {}
    category = data.get("category") if data.get("category") in category_ids() else "autres"
    concepts = [str(c).strip()[:40] for c in data.get("concepts") or [] if str(c).strip()][:6]
    return {"category": category, "keyword": (data.get("keyword") or "").strip()[:24],
            "concepts": concepts, "news": bool(data.get("news"))}
