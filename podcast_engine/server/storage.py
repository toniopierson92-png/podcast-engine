"""Stockage des fichiers d'épisode. Disque local aujourd'hui ; une implémentation Google
Cloud Storage pourra implémenter la même interface sans toucher au reste du serveur."""

from __future__ import annotations

import shutil
from abc import ABC, abstractmethod
from pathlib import Path

EPISODE_FILES = ("episode.mp3", "transcript.md", "sources.json", "report.json", "script.json", "params.json")


class Storage(ABC):
    @abstractmethod
    def put_episode(self, episode_id: str, local_dir: Path) -> None:
        """Range le dossier produit par le moteur sous l'identifiant d'épisode."""

    @abstractmethod
    def local_path(self, episode_id: str, name: str | None = None) -> Path:
        """Chemin local d'un fichier (ou du dossier) de l'épisode, pour le lire ou le servir."""

    @abstractmethod
    def exists(self, episode_id: str) -> bool: ...


class LocalStorage(Storage):
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _dir(self, episode_id: str) -> Path:
        if not episode_id.replace("_", "").isalnum():
            raise ValueError("identifiant d'épisode invalide")
        return self.root / episode_id

    def put_episode(self, episode_id: str, local_dir: Path) -> None:
        dest = self._dir(episode_id)
        dest.mkdir(parents=True, exist_ok=True)
        for name in EPISODE_FILES:
            src = Path(local_dir) / name
            if src.exists():
                shutil.copy2(src, dest / name)

    def local_path(self, episode_id: str, name: str | None = None) -> Path:
        d = self._dir(episode_id)
        if name is None:
            return d
        if name not in EPISODE_FILES:
            raise ValueError("fichier inconnu")
        return d / name

    def exists(self, episode_id: str) -> bool:
        return (self._dir(episode_id) / "episode.mp3").exists()
