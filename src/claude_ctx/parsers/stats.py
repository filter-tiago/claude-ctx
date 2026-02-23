"""Parser for ~/.claude/stats-cache.json."""

import json
from pathlib import Path
from typing import Optional

from ..models import DailyActivity, ModelUsage, Stats


def get_stats_path() -> Path:
    """Get the path to stats-cache.json."""
    return Path.home() / ".claude" / "stats-cache.json"


def parse_stats(path: Optional[Path] = None) -> Stats:
    """
    Parse stats-cache.json and return Stats object.
    """
    stats_path = path or get_stats_path()

    if not stats_path.exists():
        return Stats()

    try:
        with open(stats_path, "r") as f:
            data = json.load(f)
    except (json.JSONDecodeError, IOError):
        return Stats()

    # Parse daily activity
    daily_activity = []
    for item in data.get("dailyActivity", []):
        try:
            daily_activity.append(DailyActivity(**item))
        except ValueError:
            continue

    # Parse model usage
    model_usage = {}
    for model_name, usage_data in data.get("modelUsage", {}).items():
        try:
            model_usage[model_name] = ModelUsage(**usage_data)
        except ValueError:
            continue

    return Stats(
        totalSessions=data.get("totalSessions", 0),
        totalMessages=data.get("totalMessages", 0),
        dailyActivity=daily_activity,
        modelUsage=model_usage,
    )
