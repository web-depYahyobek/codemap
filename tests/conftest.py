"""Shared pytest fixtures."""

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLES = REPO_ROOT / "samples"


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    """A fresh SQLite index location per test."""
    return tmp_path / "index.sqlite"
