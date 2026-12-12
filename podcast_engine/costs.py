"""Suivi des jetons et estimation du coût, étape par étape.

Les prix viennent de data/pricing.toml. Le coût est calculé à la date du jour et,
pour anticiper les hausses, à la date de la prochaine période tarifaire.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from datetime import date

from podcast_engine.config import load_toml


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0  # sortie + réflexion (facturée comme de la sortie)
    thinking_tokens: int = 0  # détail, déjà inclus dans output_tokens
    search_queries: int = 0

    def __iadd__(self, other: "Usage") -> "Usage":
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.thinking_tokens += other.thinking_tokens
        self.search_queries += other.search_queries
        return self


def _parse(d: str | None) -> date | None:
    return date.fromisoformat(d) if d else None


def model_price(model: str, on: date) -> tuple[float, float]:
    """Prix (entrée, sortie) en $ par million de jetons pour un modèle à une date."""
    models = load_toml("pricing.toml")["models"]
    if model not in models:
        raise KeyError(
            f"Prix inconnu pour le modèle « {model} ». Ajoutez-le dans podcast_engine/data/pricing.toml."
        )
    for period in models[model]["periods"]:
        start, end = _parse(period.get("start")), _parse(period.get("end"))
        if (start is None or on >= start) and (end is None or on <= end):
            return float(period["input"]), float(period["output"])
    raise KeyError(f"Aucune période tarifaire pour « {model} » au {on.isoformat()}.")


def next_price_change(models: list[str], after: date) -> date | None:
    """Première date de changement de prix après `after`, parmi les modèles donnés."""
    table = load_toml("pricing.toml")["models"]
    candidates = []
    for m in models:
        for period in table.get(m, {}).get("periods", []):
            start = _parse(period.get("start"))
            if start and start > after:
                candidates.append(start)
    return min(candidates) if candidates else None


def search_cost(queries: int) -> float:
    cfg = load_toml("pricing.toml")["search"]
    if cfg.get("assume_free_quota", False):
        return 0.0
    return queries * float(cfg["price_per_1000"]) / 1000.0


@dataclass
class StepRecord:
    step: str
    model: str
    usage: Usage = field(default_factory=Usage)
    calls: int = 0


class CostTracker:
    """Accumule l'usage par étape. Sûr en multithread (recherches parallèles)."""

    def __init__(self) -> None:
        self._steps: dict[str, StepRecord] = {}
        self._lock = threading.Lock()

    def add(self, step: str, model: str, usage: Usage) -> None:
        with self._lock:
            key = f"{step}:{model}"
            rec = self._steps.setdefault(key, StepRecord(step=step, model=model))
            rec.usage += usage
            rec.calls += 1

    @property
    def records(self) -> list[StepRecord]:
        return list(self._steps.values())

    def total_search_queries(self) -> int:
        return sum(r.usage.search_queries for r in self.records)

    def report(self, on: date | None = None) -> dict:
        on = on or date.today()
        models = sorted({r.model for r in self.records})
        dates = {"today": on}
        change = next_price_change(models, on)
        if change:
            dates["next_pricing"] = change
        out: dict = {"steps": [], "totals": {}}
        totals = {k: 0.0 for k in dates}
        for rec in self.records:
            row = {
                "step": rec.step,
                "model": rec.model,
                "calls": rec.calls,
                "input_tokens": rec.usage.input_tokens,
                "output_tokens": rec.usage.output_tokens,
                "thinking_tokens": rec.usage.thinking_tokens,
                "search_queries": rec.usage.search_queries,
                "cost_usd": {},
            }
            for label, d in dates.items():
                pin, pout = model_price(rec.model, d)
                cost = rec.usage.input_tokens * pin / 1e6 + rec.usage.output_tokens * pout / 1e6
                cost += search_cost(rec.usage.search_queries)
                row["cost_usd"][label] = round(cost, 5)
                totals[label] += cost
            out["steps"].append(row)
        for label, d in dates.items():
            out["totals"][label] = {"date": d.isoformat(), "cost_usd": round(totals[label], 4)}
        cfg = load_toml("pricing.toml")["search"]
        out["search_pricing_note"] = (
            "Recherches comptées à 0 $ (quota gratuit supposé)."
            if cfg.get("assume_free_quota")
            else f"Recherches comptées à {cfg['price_per_1000']} $ / 1000 (au-delà des "
            f"{cfg['free_requests_per_month']} gratuites par mois)."
        )
        return out
