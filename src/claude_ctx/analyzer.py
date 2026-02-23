"""Session analyzer for detecting patterns where things went wrong."""

import re
from dataclasses import dataclass, field
from typing import Optional
from collections import Counter

from .models import SessionDetail, Message


@dataclass
class PatternMatch:
    """A detected pattern in a session."""

    id: str
    type: str  # "user_correction" or "rework"
    description: str
    conversation_turn: int
    context: str  # Surrounding conversation for LLM verification
    confidence: str  # "keyword_match" or "verified"
    user_message: Optional[str] = None
    assistant_message: Optional[str] = None


@dataclass
class ReworkPattern:
    """A detected rework pattern (file edited multiple times or reverted)."""

    file_path: str
    edit_count: int
    turns: list[int]


# Regex patterns for user corrections
CORRECTION_PATTERNS = [
    # Direct negation
    (r"\bno\b[,.]?\s", "User said 'no'"),
    (r"\bwrong\b", "User said 'wrong'"),
    (r"\bthat'?s?\s+not\s+(right|correct|what)", "User indicated incorrectness"),
    # Redirection
    (r"\bactually\b[,.]?\s", "User said 'actually' (redirect)"),
    (r"\bi\s+meant\b", "User clarified intent with 'I meant'"),
    (r"\bnot\s+what\s+i\b", "User said 'not what I'"),
    (r"\btry\s+again\b", "User asked to try again"),
    # Corrections
    (r"\binstead\b", "User suggested alternative"),
    (r"\bshould\s+(be|have)\b", "User corrected what should be"),
    (r"\bdon'?t\b.*\bthat\b", "User said don't do that"),
    (r"\bstop\b", "User asked to stop"),
    (r"\bundo\b", "User asked to undo"),
    (r"\brevert\b", "User asked to revert"),
    (r"\bwait\b", "User asked to wait"),
    # Frustration indicators
    (r"\bi\s+already\s+(said|told|mentioned)\b", "User repeated themselves"),
    (r"\bas\s+i\s+said\b", "User repeated themselves"),
]

# Compile patterns for efficiency
COMPILED_PATTERNS = [(re.compile(p, re.IGNORECASE), desc) for p, desc in CORRECTION_PATTERNS]


def _extract_file_edits(messages: list[Message]) -> dict[str, list[int]]:
    """
    Extract file edit operations from tool calls.

    Returns: dict mapping file_path -> list of turn indices
    """
    file_edits: dict[str, list[int]] = {}

    for turn_idx, msg in enumerate(messages):
        if msg.role != "assistant":
            continue

        for tool_call in msg.tool_calls:
            # Track Edit and Write tool calls
            if tool_call.tool_name in ("Edit", "Write"):
                file_path = tool_call.input.get("file_path", "")
                if file_path:
                    if file_path not in file_edits:
                        file_edits[file_path] = []
                    file_edits[file_path].append(turn_idx)

    return file_edits


def _get_conversation_context(
    messages: list[Message],
    turn_idx: int,
    window: int = 2,
) -> str:
    """Get conversation context around a turn for LLM verification."""
    start = max(0, turn_idx - window)
    end = min(len(messages), turn_idx + window + 1)

    context_parts = []
    for i in range(start, end):
        msg = messages[i]
        role = "User" if msg.role == "user" else "Assistant"
        content = msg.content[:500]  # Truncate for context
        marker = ">>> " if i == turn_idx else ""
        context_parts.append(f"{marker}{role} (turn {i}): {content}")

    return "\n\n".join(context_parts)


def detect_keyword_patterns(session: SessionDetail) -> list[PatternMatch]:
    """
    Detect user correction patterns using keyword matching.

    This is the fast, free first pass. Patterns should be verified
    with LLM for accuracy.
    """
    patterns: list[PatternMatch] = []
    pattern_id = 0

    for turn_idx, msg in enumerate(session.messages):
        if msg.role != "user":
            continue

        content_lower = msg.content.lower()

        # Check each correction pattern
        for regex, description in COMPILED_PATTERNS:
            if regex.search(content_lower):
                # Get previous assistant message if exists
                prev_assistant = None
                for prev_idx in range(turn_idx - 1, -1, -1):
                    if session.messages[prev_idx].role == "assistant":
                        prev_assistant = session.messages[prev_idx].content[:300]
                        break

                pattern_id += 1
                patterns.append(PatternMatch(
                    id=f"pattern-{pattern_id}",
                    type="user_correction",
                    description=description,
                    conversation_turn=turn_idx,
                    context=_get_conversation_context(session.messages, turn_idx),
                    confidence="keyword_match",
                    user_message=msg.content[:500],
                    assistant_message=prev_assistant,
                ))
                break  # Only one pattern per message

    return patterns


def detect_rework_patterns(session: SessionDetail) -> list[PatternMatch]:
    """
    Detect rework patterns: files edited 3+ times.

    This indicates Claude had to repeatedly fix the same file,
    suggesting the initial approach was wrong.
    """
    patterns: list[PatternMatch] = []

    file_edits = _extract_file_edits(session.messages)

    for file_path, turns in file_edits.items():
        if len(turns) >= 3:
            # Find the turn where rework became apparent (3rd edit)
            third_edit_turn = turns[2]

            patterns.append(PatternMatch(
                id=f"rework-{file_path}",
                type="rework",
                description=f"File '{file_path}' edited {len(turns)} times",
                conversation_turn=third_edit_turn,
                context=_get_conversation_context(session.messages, third_edit_turn),
                confidence="detected",
            ))

    return patterns


def detect_patterns(session: SessionDetail) -> list[PatternMatch]:
    """
    Detect all patterns in a session.

    Combines keyword matching and rework detection.
    Returns patterns sorted by conversation turn.
    """
    patterns = []

    # Keyword-based correction detection
    patterns.extend(detect_keyword_patterns(session))

    # Rework pattern detection
    patterns.extend(detect_rework_patterns(session))

    # Sort by conversation turn
    patterns.sort(key=lambda p: p.conversation_turn)

    return patterns
