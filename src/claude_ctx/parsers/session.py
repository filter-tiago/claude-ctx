"""Parser for session JSONL files in ~/.claude/projects/."""

import json
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

from ..models import IndividualSession, Message, SessionDetail, ToolCall


def decode_project_path(encoded_name: str) -> str:
    """
    Decode project path from directory name.

    Example: '-Users-alice-workspace-project' -> '/Users/alice/workspace/project'
    """
    # Replace leading dash and all subsequent dashes with slashes
    if encoded_name.startswith("-"):
        encoded_name = encoded_name[1:]
    return "/" + encoded_name.replace("-", "/")


def encode_project_path(path: str) -> str:
    """
    Encode project path to directory name.

    Example: '/Users/alice/workspace/project' -> '-Users-alice-workspace-project'
    """
    # Remove leading slash and replace all slashes with dashes
    if path.startswith("/"):
        path = path[1:]
    return "-" + path.replace("/", "-")


def get_projects_dir() -> Path:
    """Get the path to the projects directory."""
    return Path.home() / ".claude" / "projects"


def find_session_file(session_id: str) -> Optional[tuple[Path, str]]:
    """
    Find the session file by session_id.

    Returns tuple of (file_path, project_path) or None if not found.
    """
    projects_dir = get_projects_dir()
    if not projects_dir.exists():
        return None

    # Session ID could be full UUID or partial
    for project_dir in projects_dir.iterdir():
        if not project_dir.is_dir():
            continue

        # Look for matching session file
        for session_file in project_dir.glob("*.jsonl"):
            if session_file.stem.startswith(session_id):
                project_path = decode_project_path(project_dir.name)
                return (session_file, project_path)

    return None


def _extract_text_content(content: Any) -> str:
    """Extract text content from message content field."""
    if isinstance(content, str):
        return content

    if isinstance(content, list):
        text_parts = []
        for block in content:
            if isinstance(block, dict):
                if block.get("type") == "text":
                    text_parts.append(block.get("text", ""))
        return "\n".join(text_parts)

    return ""


def _extract_tool_calls(content: Any) -> list[ToolCall]:
    """Extract tool calls from assistant message content."""
    if not isinstance(content, list):
        return []

    tool_calls = []
    for block in content:
        if isinstance(block, dict) and block.get("type") == "tool_use":
            tool_calls.append(ToolCall(
                tool_name=block.get("name", "unknown"),
                tool_id=block.get("id", ""),
                input=block.get("input", {})
            ))

    return tool_calls


def _has_thinking(content: Any) -> bool:
    """Check if assistant message has thinking blocks."""
    if not isinstance(content, list):
        return False

    return any(
        isinstance(block, dict) and block.get("type") == "thinking"
        for block in content
    )


def parse_session(session_id: str) -> Optional[SessionDetail]:
    """
    Parse a session JSONL file and return session details.

    Filters out:
    - file-history-snapshot entries
    - isMeta: true entries
    """
    result = find_session_file(session_id)
    if not result:
        return None

    session_file, project_path = result

    messages: list[Message] = []
    slug: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    full_session_id: str = session_file.stem

    with open(session_file, "r") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue

            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue

            # Skip file-history-snapshot entries
            if data.get("type") == "file-history-snapshot":
                continue

            # Skip meta messages
            if data.get("isMeta", False):
                continue

            # Extract slug if present
            if not slug and data.get("slug"):
                slug = data["slug"]

            # Parse timestamp
            timestamp_str = data.get("timestamp")
            if not timestamp_str:
                continue

            try:
                timestamp = datetime.fromisoformat(timestamp_str.replace("Z", "+00:00"))
            except ValueError:
                continue

            # Track first and last timestamps
            if created_at is None or timestamp < created_at:
                created_at = timestamp
            if updated_at is None or timestamp > updated_at:
                updated_at = timestamp

            # Extract message data
            msg_type = data.get("type")
            msg_data = data.get("message", {})
            role = msg_data.get("role")

            if role not in ("user", "assistant"):
                continue

            content = msg_data.get("content", "")
            text_content = _extract_text_content(content)

            # Skip empty messages
            if not text_content.strip() and role == "user":
                continue

            tool_calls = []
            has_thinking = False
            model = None

            if role == "assistant":
                tool_calls = _extract_tool_calls(content)
                has_thinking = _has_thinking(content)
                model = msg_data.get("model")

            messages.append(Message(
                role=role,  # type: ignore
                content=text_content,
                timestamp=timestamp,
                uuid=data.get("uuid", ""),
                tool_calls=tool_calls,
                model=model,
                has_thinking=has_thinking,
            ))

    if not messages:
        return None

    # Sort messages by timestamp
    messages.sort(key=lambda m: m.timestamp)

    return SessionDetail(
        session_id=full_session_id,
        project=project_path,
        slug=slug,
        messages=messages,
        created_at=created_at or datetime.now(),
        updated_at=updated_at or datetime.now(),
        message_count=len(messages),
    )


def list_all_sessions(
    project_filter: Optional[str] = None,
    search: Optional[str] = None,
    include_agents: bool = False,
) -> list[IndividualSession]:
    """
    Scan all session files and return individual session metadata.

    This is faster than parse_session() as it only extracts minimal metadata.
    """
    from .projects import _build_path_mapping

    projects_dir = get_projects_dir()
    if not projects_dir.exists():
        return []

    # Build mapping from encoded directory name -> real path
    # This is needed because the naive decode is lossy (dashes in paths)
    path_mapping = _build_path_mapping()

    sessions: list[IndividualSession] = []

    for project_dir in projects_dir.iterdir():
        if not project_dir.is_dir():
            continue

        # Use path mapping for accurate path, fallback to naive decode
        dir_name = project_dir.name
        if dir_name in path_mapping:
            project_path = path_mapping[dir_name]
        else:
            project_path = decode_project_path(dir_name)

        # Apply project filter (exact match for full paths, substring for partial)
        if project_filter:
            if project_filter.startswith("/"):
                # Full path - require exact match
                if project_path != project_filter:
                    continue
            elif project_filter.lower() not in project_path.lower():
                # Partial filter - substring match
                continue

        for session_file in project_dir.glob("*.jsonl"):
            session_id = session_file.stem
            is_agent = session_id.startswith("agent-")

            # Skip agent sessions unless requested
            if is_agent and not include_agents:
                continue

            # Quick metadata extraction without full parse
            try:
                metadata = _extract_session_metadata(session_file)
                if metadata is None:
                    continue

                last_prompt, timestamp, message_count = metadata

                # Apply search filter
                if search and search.lower() not in last_prompt.lower():
                    continue

                sessions.append(IndividualSession(
                    session_id=session_id,
                    project=project_path,
                    last_prompt=last_prompt[:200],
                    timestamp=timestamp,
                    message_count=message_count,
                    is_agent=is_agent,
                ))
            except Exception:
                # Skip problematic files
                continue

    # Sort by most recent first
    sessions.sort(key=lambda s: s.timestamp, reverse=True)

    return sessions


def _extract_session_metadata(
    session_file: Path,
) -> Optional[tuple[str, datetime, int]]:
    """
    Extract minimal metadata from a session file.

    Returns (last_prompt, last_timestamp, message_count) or None.
    """
    last_prompt = ""
    last_timestamp: Optional[datetime] = None
    message_count = 0

    with open(session_file, "r") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue

            try:
                data = json.loads(line)
            except json.JSONDecodeError:
                continue

            # Skip non-message entries
            msg_type = data.get("type")
            if msg_type not in ("user", "assistant"):
                continue

            # Skip meta messages
            if data.get("isMeta", False):
                continue

            message_count += 1

            # Parse timestamp
            timestamp_str = data.get("timestamp")
            if timestamp_str:
                try:
                    ts = datetime.fromisoformat(timestamp_str.replace("Z", "+00:00"))
                    if last_timestamp is None or ts > last_timestamp:
                        last_timestamp = ts
                except ValueError:
                    pass

            # Extract user prompts
            if msg_type == "user":
                msg_data = data.get("message", {})
                content = msg_data.get("content", "")
                text = _extract_text_content(content)
                if text.strip():
                    last_prompt = text.strip()

    if message_count == 0 or last_timestamp is None:
        return None

    return (last_prompt, last_timestamp, message_count)
