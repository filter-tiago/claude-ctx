"""Caching for session analysis results."""

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

# Cache file location for analysis results
ANALYSIS_CACHE_FILE = Path.home() / ".claude" / "ctx-analysis.json"


def _load_cache() -> dict[str, Any]:
    """Load analysis cache from disk."""
    if not ANALYSIS_CACHE_FILE.exists():
        return {}

    try:
        with open(ANALYSIS_CACHE_FILE, "r") as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError):
        return {}


def _save_cache(cache: dict[str, Any]) -> None:
    """Save analysis cache to disk."""
    ANALYSIS_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(ANALYSIS_CACHE_FILE, "w") as f:
        json.dump(cache, f, indent=2)


def get_cached_analysis(session_id: str) -> Optional[dict[str, Any]]:
    """
    Get cached analysis for a session.

    Returns the full analysis result or None if not cached.

    Cache structure per session:
    {
        "analyzed_at": "2024-12-29T...",
        "patterns": [...],
        "skills_generated": [...]
    }
    """
    cache = _load_cache()
    return cache.get(session_id)


def cache_analysis(
    session_id: str,
    patterns: list[dict[str, Any]],
    skills_generated: Optional[list[str]] = None,
) -> None:
    """
    Cache analysis results for a session.

    Args:
        session_id: The session ID
        patterns: List of detected patterns (serialized)
        skills_generated: Optional list of skill names generated
    """
    cache = _load_cache()

    cache[session_id] = {
        "analyzed_at": datetime.now().isoformat(),
        "patterns": patterns,
        "skills_generated": skills_generated or [],
    }

    _save_cache(cache)


def update_skills_generated(session_id: str, skill_name: str) -> None:
    """
    Update the skills_generated list for a cached analysis.

    Called when a skill is created from an analysis pattern.
    """
    cache = _load_cache()

    if session_id not in cache:
        return

    if "skills_generated" not in cache[session_id]:
        cache[session_id]["skills_generated"] = []

    if skill_name not in cache[session_id]["skills_generated"]:
        cache[session_id]["skills_generated"].append(skill_name)
        _save_cache(cache)


def clear_analysis_cache(session_id: Optional[str] = None) -> None:
    """
    Clear analysis cache.

    If session_id is provided, only clear that session.
    Otherwise, clear all cached analyses.
    """
    if session_id is None:
        # Clear entire cache
        if ANALYSIS_CACHE_FILE.exists():
            ANALYSIS_CACHE_FILE.unlink()
    else:
        cache = _load_cache()
        if session_id in cache:
            del cache[session_id]
            _save_cache(cache)
