"""Outils texte : comptage de mots, normalisation, balises de jeu."""

from __future__ import annotations

import re
import unicodedata

# Balises de jeu neutres utilisées dans le script (en français, entre crochets),
# converties au moment de la synthèse vers la syntaxe Gemini TTS (anglais, chevrons).
STAGE_TAGS = {
    "rire": "<laugh>",
    "petit rire": "<chuckle>",
    "soupir": "<sigh>",
    "pause": "<short pause>",
    "longue pause": "<long pause>",
    "hésitation": "<short pause>",
    "surprise": "<gasp>",
}
_TAG_RE = re.compile(r"\[([^\[\]]{1,30})\]")
_WORD_RE = re.compile(r"[\wÀ-ÿ'’-]+", re.UNICODE)


def strip_tags(text: str) -> str:
    return re.sub(r"\s{2,}", " ", _TAG_RE.sub("", text)).strip()


def count_words(text: str) -> int:
    return len(_WORD_RE.findall(strip_tags(text)))


def tags_to_tts(text: str) -> str:
    """Convertit [rire] → <laugh>. Les balises inconnues sont retirées (elles seraient lues)."""

    def repl(m: re.Match) -> str:
        key = m.group(1).strip().lower()
        return STAGE_TAGS.get(key, "")

    return re.sub(r"\s{2,}", " ", _TAG_RE.sub(repl, text)).strip()


def tags_to_transcript(text: str) -> str:
    return _TAG_RE.sub(lambda m: f"*({m.group(1).strip()})*", text)


def normalize_subject(subject: str) -> str:
    s = unicodedata.normalize("NFKD", subject.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return " ".join(s.split())


def slugify(text: str, max_len: int = 50) -> str:
    return normalize_subject(text).replace(" ", "-")[:max_len].strip("-") or "episode"


# Mots vides ignorés pour comparer deux sujets (déjà normalisés : minuscules, sans accents).
STOPWORDS = set("""
a au aux avec ce ces cette c comment d dans de des du elle elles en est et etre il ils
j l la le les leur leurs lui m ma mais me mes moi mon n ne nos notre nous on ou par pas
plus pour pourquoi qu quand que quel quelle quelles quels qui quoi s sa sans se ses si son
sont sur t ta te tes toi ton tu un une vos votre vous y faire fait font peut peuvent tout
tous toute toutes tres entre vers chez sous apres avant depuis
""".split())


def topic_words(text: str) -> set[str]:
    """Mots significatifs d'un sujet, pour repérer un sujet déjà traité."""
    words = set()
    for w in normalize_subject(text).split():
        if len(w) < 3 or w in STOPWORDS:
            continue
        # Pluriels simples : « volcans » = « volcan ».
        words.add(w[:-1] if len(w) > 4 and w.endswith(("s", "x")) else w)
    return words
