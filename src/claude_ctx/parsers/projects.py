"""Parser for projects directory in ~/.claude/projects/."""

import json
from datetime import datetime
from pathlib import Path
from typing import Optional

from ..models import Project
from .session import get_projects_dir


def _build_path_mapping() -> dict[str, str]:
    """
    Build a mapping from encoded directory name to real path.

    Uses history.jsonl as the source of truth since it has real paths.
    The encoding is lossy (dashes in paths can't be distinguished from separators).
    """
    history_path = Path.home() / ".claude" / "history.jsonl"
    mapping: dict[str, str] = {}

    if not history_path.exists():
        return mapping

    try:
        with open(history_path, "r") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    data = json.loads(line)
                    real_path = data.get("project", "")
                    if real_path:
                        # Encode the real path to match directory name
                        encoded = _encode_path(real_path)
                        mapping[encoded] = real_path
                except json.JSONDecodeError:
                    continue
    except (OSError, IOError):
        pass

    return mapping


def _encode_path(path: str) -> str:
    """
    Encode a path to match Claude's directory naming convention.

    Claude replaces both '/' and '.' with '-'.
    Example: '/Users/alice/.claude/tools' -> '-Users-alice--claude-tools'
    """
    if path.startswith("/"):
        path = path[1:]
    # Claude replaces both slashes and dots with dashes
    return "-" + path.replace("/", "-").replace(".", "-")


def _shorten_path(path: str) -> str:
    """
    Shorten a path for display.

    /Users/alice/workspace/project -> ~/workspace/project
    """
    home = str(Path.home())
    if path.startswith(home):
        return "~" + path[len(home):]
    return path


def _get_last_segment(path: str) -> str:
    """Get the last meaningful segment of a path."""
    parts = path.rstrip("/").split("/")
    if parts:
        return parts[-1]
    return path


def parse_projects() -> list[Project]:
    """
    Parse all projects from ~/.claude/projects/.

    Returns list of Project objects sorted by last activity.
    """
    projects_dir = get_projects_dir()
    if not projects_dir.exists():
        return []

    # Build mapping from encoded directory name -> real path
    path_mapping = _build_path_mapping()

    projects: list[Project] = []

    for project_dir in projects_dir.iterdir():
        if not project_dir.is_dir():
            continue

        # Look up real path from mapping, fallback to naive decode
        dir_name = project_dir.name
        if dir_name in path_mapping:
            project_path = path_mapping[dir_name]
        else:
            # Fallback: naive decode (may be wrong for paths with dashes)
            project_path = "/" + dir_name.lstrip("-").replace("-", "/")

        display_name = _shorten_path(project_path)

        # Count sessions and find last activity
        session_files = list(project_dir.glob("*.jsonl"))
        session_count = len(session_files)

        if session_count == 0:
            continue

        # Find most recent session and count total messages
        last_activity: Optional[datetime] = None
        total_messages = 0

        for session_file in session_files:
            # Get file modification time as a proxy for last activity
            mtime = datetime.fromtimestamp(session_file.stat().st_mtime)
            if last_activity is None or mtime > last_activity:
                last_activity = mtime

            # Count messages (rough estimate - count lines)
            try:
                with open(session_file, "r") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            data = json.loads(line)
                            # Only count user and assistant messages
                            if data.get("type") in ("user", "assistant") and not data.get("isMeta"):
                                total_messages += 1
                        except json.JSONDecodeError:
                            continue
            except (OSError, IOError):
                continue

        projects.append(Project(
            path=project_path,
            display_name=display_name,
            session_count=session_count,
            last_activity=last_activity or datetime.now(),
            total_messages=total_messages,
        ))

    # Sort by last activity (most recent first)
    projects.sort(key=lambda p: p.last_activity, reverse=True)

    return projects


def get_project_names() -> list[str]:
    """Get list of project names (short form) for filtering."""
    projects = parse_projects()
    return [_get_last_segment(p.path) for p in projects]
