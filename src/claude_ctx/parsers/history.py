"""Parser for ~/.claude/history.jsonl."""

import json
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Optional

from ..models import HistoryEntry, SessionSummary


def get_history_path() -> Path:
    """Get the path to history.jsonl."""
    return Path.home() / ".claude" / "history.jsonl"


def parse_history(path: Optional[Path] = None) -> list[SessionSummary]:
    """
    Parse history.jsonl and group by project.

    Returns a list of SessionSummary objects sorted by most recent first.
    """
    history_path = path or get_history_path()

    if not history_path.exists():
        return []

    # Group entries by project
    project_entries: dict[str, list[HistoryEntry]] = defaultdict(list)

    with open(history_path, "r") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                data = json.loads(line)
                entry = HistoryEntry(**data)
                project_entries[entry.project].append(entry)
            except (json.JSONDecodeError, ValueError):
                # Skip malformed lines
                continue

    # Build session summaries
    summaries = []
    for project, entries in project_entries.items():
        if not entries:
            continue

        # Sort entries by timestamp to get the most recent
        entries.sort(key=lambda e: e.timestamp, reverse=True)
        most_recent = entries[0]

        # Convert milliseconds to datetime
        timestamp_dt = datetime.fromtimestamp(most_recent.timestamp / 1000)

        summaries.append(
            SessionSummary(
                project=project,
                last_prompt=most_recent.display[:200],  # Truncate long prompts
                timestamp=timestamp_dt,
                session_count=len(entries),
            )
        )

    # Sort by most recent first
    summaries.sort(key=lambda s: s.timestamp, reverse=True)

    return summaries
