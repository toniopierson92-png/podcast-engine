"""Nouvelles tentatives avec délai croissant (backoff exponentiel + aléa)."""

from __future__ import annotations

import logging
import random
import time
from typing import Callable, TypeVar

T = TypeVar("T")
log = logging.getLogger(__name__)

RETRYABLE_HTTP = {408, 429, 500, 502, 503, 504}


class NonRetryableError(Exception):
    """Erreur qu'il est inutile de retenter (paramètre invalide, contenu refusé...)."""


def is_retryable(exc: BaseException) -> bool:
    if isinstance(exc, NonRetryableError):
        return False
    code = getattr(exc, "code", None)
    if isinstance(code, int):
        return code in RETRYABLE_HTTP
    # Erreurs réseau, délais dépassés, réponses vides : on retente.
    return True


def with_retries(
    fn: Callable[[], T],
    *,
    attempts: int = 4,
    base_delay: float = 2.0,
    max_delay: float = 30.0,
    label: str = "appel",
    sleep: Callable[[float], None] = time.sleep,
) -> T:
    last: BaseException | None = None
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            last = exc
            if attempt == attempts or not is_retryable(exc):
                raise
            delay = min(max_delay, base_delay * 2 ** (attempt - 1)) * (0.8 + 0.4 * random.random())
            log.warning("%s : échec (%s), nouvelle tentative %d/%d dans %.1f s",
                        label, type(exc).__name__, attempt + 1, attempts, delay)
            sleep(delay)
    assert last is not None
    raise last
