"""Affichage de la progression, en français."""

from __future__ import annotations

import sys
import threading
import time


class Progress:
    def __init__(self, quiet: bool = False, stream=None):
        self.quiet = quiet
        self.stream = stream or sys.stderr
        self._t0 = time.monotonic()
        self._lock = threading.Lock()

    def _emit(self, msg: str) -> None:
        if not self.quiet:
            elapsed = time.monotonic() - self._t0
            with self._lock:
                print(f"[{elapsed:6.1f} s] {msg}", file=self.stream, flush=True)

    def step(self, msg: str) -> None:
        self._emit(f"▶ {msg}")

    def info(self, msg: str) -> None:
        self._emit(f"  {msg}")

    def warn(self, msg: str) -> None:
        self._emit(f"  ⚠ {msg}")

    def done(self, msg: str) -> None:
        self._emit(f"✔ {msg}")
