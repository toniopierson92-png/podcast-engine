"""Étape 2 : une recherche web par sous-question, avec consignes de sources."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from podcast_engine.models import ResearchNote, Source
from podcast_engine.providers.base import SearchProvider

SOURCE_GUIDANCE = {
    "sciences_sante": "Privilégie les publications scientifiques et les organismes officiels "
                      "(OMS, Inserm, CNRS, agences sanitaires, universités).",
    "histoire_culture": "Privilégie les ouvrages, encyclopédies et institutions de référence "
                        "(musées, bibliothèques nationales, universités).",
    "actualite": "Croise plusieurs médias de sensibilités différentes et privilégie les "
                 "articles les plus récents. Date chaque information.",
    "autre": "Privilégie les sources institutionnelles et les médias reconnus.",
}
COMMON_GUIDANCE = (
    "Une ou deux recherches Google bien ciblées suffisent : chaque recherche est facturée. "
    "Appuie chaque fait important sur au moins 2 sources indépendantes. "
    "N'utilise jamais un forum, un réseau social ou un site de questions-réponses comme source "
    "principale. Signale les points incertains ou disputés."
)
SENSITIVE_GUIDANCE = (
    "Sujet sensible : reste neutre, privilégie les sources institutionnelles, "
    "ne donne aucun conseil personnel."
)
_FORUM_RE = re.compile(
    r"(reddit|quora|forum|doctissimo|jeuxvideo\.com|stackexchange|facebook|tiktok|x\.com|twitter|"
    r"yahoo answers|answers\.)", re.I)


def guidance_for(domain: str, sensitive: bool) -> str:
    parts = [SOURCE_GUIDANCE.get(domain, SOURCE_GUIDANCE["autre"]), COMMON_GUIDANCE]
    if sensitive:
        parts.append(SENSITIVE_GUIDANCE)
    return " ".join(parts)


def is_forum(source: Source) -> bool:
    return bool(_FORUM_RE.search(f"{source.title} {source.url}"))


class SourceRegistry:
    """Numérote les sources (S1, S2...) et supprime les doublons."""

    def __init__(self) -> None:
        self.by_key: dict[str, Source] = {}

    def add(self, src: Source) -> Source:
        key = src.url or src.title
        if key not in self.by_key:
            self.by_key[key] = Source(id=f"S{len(self.by_key) + 1}", title=src.title, url=src.url)
        return self.by_key[key]

    def all(self) -> list[Source]:
        return list(self.by_key.values())


def run_research(search: SearchProvider, questions: list[str], domain: str, sensitive: bool,
                 model: str, thinking: str | None, tracker, progress, max_workers: int = 4
                 ) -> tuple[list[ResearchNote], list[Source]]:
    guidance = guidance_for(domain, sensitive)

    def one(i_q):
        i, q = i_q
        res = search.search(q, guidance, model, thinking)
        tracker.add("research", model, res.usage)
        progress.info(f"recherche {i + 1}/{len(questions)} : {len(res.sources)} source(s)")
        return q, res

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        results = list(pool.map(one, enumerate(questions)))

    registry = SourceRegistry()
    notes: list[ResearchNote] = []
    for q, res in results:
        kept = [registry.add(s) for s in res.sources if not is_forum(s)]
        notes.append(ResearchNote(question=q, answer=res.answer, sources=kept, queries=res.queries))
    return notes, registry.all()
