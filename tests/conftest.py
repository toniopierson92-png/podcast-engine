import shutil

import pytest

from podcast_engine.config import Settings
from podcast_engine.progress import Progress


@pytest.fixture
def settings(tmp_path):
    s = Settings.from_env()
    s.api_key = None
    s.cache_dir = tmp_path / "cache"
    s.output_dir = tmp_path / "output"
    s.assets_dir = tmp_path / "assets"
    return s


@pytest.fixture
def progress():
    return Progress(quiet=True)


requires_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg absent")
