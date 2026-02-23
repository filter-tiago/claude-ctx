"""Pytest fixtures for claude-ctx tests."""

import os
import tempfile
from pathlib import Path
from typing import Generator

import pytest


@pytest.fixture
def temp_db_path() -> Generator[Path, None, None]:
    """Create a temporary database path for testing (file does not exist yet)."""
    # Create a temp directory and construct a path within it
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "test_coach.db"
        yield path
        # Cleanup happens automatically when temp dir is deleted


@pytest.fixture
def temp_dir() -> Generator[Path, None, None]:
    """Create a temporary directory for testing."""
    with tempfile.TemporaryDirectory() as d:
        yield Path(d)
