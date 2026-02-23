"""Heuristic detection for Prompt Coach.

Detects three types of signals that indicate a prompt could be improved:
1. Correction signals - User corrected Claude's understanding
2. Ambiguity signals - Claude asked for clarification
3. Inefficiency signals - High tool call count or repeated file reads
"""

import re
from dataclasses import dataclass, field
from typing import Optional

from .models import SessionDetail, Message


@dataclass
class DetectedSignal:
    """A detected signal indicating a prompt could be improved."""

    session_id: str
    message_index: int
    original_prompt: str
    signal_type: str  # 'correction', 'ambiguity', 'inefficiency'
    keywords: list[str] = field(default_factory=list)


# Correction signal patterns
CORRECTION_PATTERNS = [
    (r"\bno\b[,.]?\s", "no"),
    (r"\bwrong\b", "wrong"),
    (r"\bthat'?s?\s+not\b", "that's not"),
    (r"\bactually\b[,.]?\s", "actually"),
    (r"\bi\s+meant\b", "i meant"),
    (r"\bnot\s+what\s+i\b", "not what i"),
    (r"\btry\s+again\b", "try again"),
    (r"\binstead\b", "instead"),
    (r"\bshould\s+(be|have)\b", "should be/have"),
    (r"\bdon'?t\b.*\bthat\b", "don't do that"),
    (r"\bstop\b", "stop"),
    (r"\bundo\b", "undo"),
    (r"\brevert\b", "revert"),
    (r"\bi\s+already\s+(said|told|mentioned)\b", "i already said"),
    (r"\bas\s+i\s+said\b", "as i said"),
]

COMPILED_CORRECTION_PATTERNS = [
    (re.compile(pattern, re.IGNORECASE), keyword)
    for pattern, keyword in CORRECTION_PATTERNS
]

# Clarification question patterns (in assistant messages)
CLARIFICATION_PATTERNS = [
    r"could you (clarify|explain|specify)",
    r"can you (clarify|explain|specify)",
    r"what do you mean",
    r"which (one|file|function)",
    r"do you want",
    r"should i",
    r"are you referring to",
    r"please (clarify|specify|provide more)",
]

COMPILED_CLARIFICATION_PATTERNS = [
    re.compile(pattern, re.IGNORECASE)
    for pattern in CLARIFICATION_PATTERNS
]

# Thresholds for inefficiency detection
HIGH_TOOL_COUNT_THRESHOLD = 6  # Tools after a single prompt
REPEATED_READ_THRESHOLD = 3   # Same file read multiple times


def detect_correction_signals(session: SessionDetail) -> list[DetectedSignal]:
    """
    Detect user correction signals in a session.

    Looks for keywords/phrases in user messages that indicate
    Claude misunderstood their intent.
    """
    signals: list[DetectedSignal] = []

    for idx, msg in enumerate(session.messages):
        if msg.role != "user":
            continue

        content_lower = msg.content.lower()
        matched_keywords: list[str] = []

        for regex, keyword in COMPILED_CORRECTION_PATTERNS:
            if regex.search(content_lower):
                matched_keywords.append(keyword)

        if matched_keywords:
            signals.append(DetectedSignal(
                session_id=session.session_id,
                message_index=idx,
                original_prompt=msg.content,
                signal_type="correction",
                keywords=matched_keywords,
            ))

    return signals


def detect_ambiguity_signals(session: SessionDetail) -> list[DetectedSignal]:
    """
    Detect ambiguity signals - prompts where Claude needed clarification.

    Checks for:
    - AskUserQuestion tool usage (explicit clarification request)
    - Clarifying question patterns in assistant responses
    """
    signals: list[DetectedSignal] = []

    for idx, msg in enumerate(session.messages):
        if msg.role != "assistant":
            continue

        # Check for AskUserQuestion tool
        ask_tool_used = any(
            tc.tool_name == "AskUserQuestion"
            for tc in msg.tool_calls
        )

        # Check for clarifying question patterns in response
        has_clarifying_question = any(
            pattern.search(msg.content)
            for pattern in COMPILED_CLARIFICATION_PATTERNS
        )

        if ask_tool_used or has_clarifying_question:
            # Find the preceding user message
            prev_user_idx = None
            prev_user_prompt = ""
            for prev_idx in range(idx - 1, -1, -1):
                if session.messages[prev_idx].role == "user":
                    prev_user_idx = prev_idx
                    prev_user_prompt = session.messages[prev_idx].content
                    break

            if prev_user_idx is not None:
                signals.append(DetectedSignal(
                    session_id=session.session_id,
                    message_index=prev_user_idx,
                    original_prompt=prev_user_prompt,
                    signal_type="ambiguity",
                    keywords=["AskUserQuestion" if ask_tool_used else "clarifying_question"],
                ))

    return signals


def detect_inefficiency_signals(session: SessionDetail) -> list[DetectedSignal]:
    """
    Detect inefficiency signals - prompts that led to excessive tool usage.

    Checks for:
    - High tool call count after a single prompt
    - Same file being read 3+ times (indicates confusion)
    """
    signals: list[DetectedSignal] = []

    # Track file read counts across the session
    file_read_counts: dict[str, int] = {}
    file_read_first_user_idx: dict[str, int] = {}

    last_user_idx: Optional[int] = None
    last_user_prompt: str = ""

    for idx, msg in enumerate(session.messages):
        if msg.role == "user":
            last_user_idx = idx
            last_user_prompt = msg.content
            continue

        if msg.role == "assistant" and last_user_idx is not None:
            tool_count = len(msg.tool_calls)

            # Check for high tool count
            if tool_count >= HIGH_TOOL_COUNT_THRESHOLD:
                # Don't duplicate if we already flagged this prompt
                existing = [s for s in signals if s.message_index == last_user_idx]
                if not existing:
                    signals.append(DetectedSignal(
                        session_id=session.session_id,
                        message_index=last_user_idx,
                        original_prompt=last_user_prompt,
                        signal_type="inefficiency",
                        keywords=["high_tool_count"],
                    ))

            # Track file reads
            for tc in msg.tool_calls:
                if tc.tool_name == "Read":
                    file_path = tc.input.get("file_path") or tc.input.get("file", "")
                    if file_path:
                        file_read_counts[file_path] = file_read_counts.get(file_path, 0) + 1
                        if file_path not in file_read_first_user_idx and last_user_idx is not None:
                            file_read_first_user_idx[file_path] = last_user_idx

    # Check for repeated reads of same file
    for file_path, count in file_read_counts.items():
        if count >= REPEATED_READ_THRESHOLD:
            user_idx = file_read_first_user_idx.get(file_path)
            if user_idx is not None:
                # Don't duplicate if already flagged
                existing = [s for s in signals if s.message_index == user_idx and "repeated_read" in s.keywords]
                if not existing:
                    # Find if there's already a signal for this index
                    for signal in signals:
                        if signal.message_index == user_idx:
                            signal.keywords.append("repeated_read")
                            break
                    else:
                        # Get the original prompt
                        prompt = session.messages[user_idx].content if user_idx < len(session.messages) else ""
                        signals.append(DetectedSignal(
                            session_id=session.session_id,
                            message_index=user_idx,
                            original_prompt=prompt,
                            signal_type="inefficiency",
                            keywords=["repeated_read"],
                        ))

    return signals


def detect_all_signals(session: SessionDetail) -> list[DetectedSignal]:
    """
    Detect all signal types in a session.

    Returns signals sorted by message index.
    """
    signals: list[DetectedSignal] = []

    signals.extend(detect_correction_signals(session))
    signals.extend(detect_ambiguity_signals(session))
    signals.extend(detect_inefficiency_signals(session))

    # Sort by message index
    signals.sort(key=lambda s: s.message_index)

    return signals
