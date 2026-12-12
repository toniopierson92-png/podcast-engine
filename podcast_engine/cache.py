"""Cache sur disque des dossiers de fond et des scripts, avec durée de validité."""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any

# Durée de validité selon le type de sujet (en jours).
TTL_DAYS = {
    "intemporel": 180,
    "standard": 30,
    "actualite": 2,
}


def make_key(*parts: Any) -> str:
    raw = json.dumps(parts, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


class JsonCache:
    def __init__(self, root: Path, namespace: str, now=time.time):
        self.dir = Path(root) / namespace
        self._now = now

    def _path(self, key: str) -> Path:
        return self.dir / f"{key}.json"

    def get(self, key: str) -> Any | None:
        path = self._path(key)
        if not path.exists():
            return None
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        expires = entry.get("expires_at")
        if expires is not None and self._now() > expires:
            return None
        return entry.get("data")

    def set(self, key: str, data: Any, ttl_days: float | None, meta: dict | None = None) -> None:
        self.dir.mkdir(parents=True, exist_ok=True)
        now = self._now()
        entry = {
            "created_at": now,
            "expires_at": None if ttl_days is None else now + ttl_days * 86400,
            "meta": meta or {},
            "data": data,
        }
        tmp = self._path(key).with_suffix(".tmp")
        tmp.write_text(json.dumps(entry, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self._path(key))
