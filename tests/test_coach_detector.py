"""Tests for coach_detector.py - Heuristic detection for Prompt Coach."""

import pytest
from datetime import datetime

from claude_ctx.coach_detector import (
    detect_correction_signals,
    detect_ambiguity_signals,
    detect_inefficiency_signals,
    detect_all_signals,
    DetectedSignal,
)
from claude_ctx.models import Message, SessionDetail, ToolCall


def make_message(
    role: str,
    content: str,
    tool_calls: list[ToolCall] | None = None,
) -> Message:
    """Helper to create test messages."""
    return Message(
        role=role,  # type: ignore
        content=content,
        timestamp=datetime.now(),
        uuid="test-uuid",
        tool_calls=tool_calls or [],
    )


def make_session(messages: list[Message]) -> SessionDetail:
    """Helper to create a test session."""
    return SessionDetail(
        session_id="test-session",
        project="/test/project",
        messages=messages,
        created_at=datetime.now(),
        updated_at=datetime.now(),
        message_count=len(messages),
    )


class TestCorrectionSignals:
    """Test detection of user correction signals."""

    def test_detects_no_keyword(self):
        """Should detect 'no' as correction signal."""
        messages = [
            make_message("assistant", "I'll create the file at /src/main.py"),
            make_message("user", "No, put it in /lib instead"),
        ]
        session = make_session(messages)

        signals = detect_correction_signals(session)

        assert len(signals) == 1
        assert signals[0].signal_type == "correction"
        assert signals[0].message_index == 1
        assert "no" in signals[0].keywords

    def test_detects_wrong_keyword(self):
        """Should detect 'wrong' as correction signal."""
        messages = [
            make_message("assistant", "Here is the function"),
            make_message("user", "That's wrong, it should return a list"),
        ]
        session = make_session(messages)

        signals = detect_correction_signals(session)

        assert len(signals) == 1
        assert "wrong" in signals[0].keywords

    def test_detects_actually_keyword(self):
        """Should detect 'actually' as correction/redirect signal."""
        messages = [
            make_message("assistant", "I'll use a dictionary"),
            make_message("user", "Actually, I want a set"),
        ]
        session = make_session(messages)

        signals = detect_correction_signals(session)

        assert len(signals) == 1
        assert "actually" in signals[0].keywords

    def test_detects_i_meant_phrase(self):
        """Should detect 'I meant' phrase."""
        messages = [
            make_message("assistant", "Creating user.py"),
            make_message("user", "I meant the admin user module"),
        ]
        session = make_session(messages)

        signals = detect_correction_signals(session)

        assert len(signals) == 1
        assert "i meant" in signals[0].keywords

    def test_detects_thats_not_phrase(self):
        """Should detect 'that's not' phrase."""
        messages = [
            make_message("assistant", "Done!"),
            make_message("user", "That's not what I asked for"),
        ]
        session = make_session(messages)

        signals = detect_correction_signals(session)

        assert len(signals) == 1
        assert "that's not" in signals[0].keywords

    def test_no_false_positives_for_normal_text(self):
        """Should not flag normal conversation as correction."""
        messages = [
            make_message("assistant", "I'll help you"),
            make_message("user", "Thanks, please continue"),
        ]
        session = make_session(messages)

        signals = detect_correction_signals(session)

        assert len(signals) == 0

    def test_only_checks_user_messages(self):
        """Should only check user messages for correction signals."""
        messages = [
            make_message("assistant", "No, that's not right in the code"),
            make_message("user", "Please fix the bug"),
        ]
        session = make_session(messages)

        signals = detect_correction_signals(session)

        assert len(signals) == 0


class TestAmbiguitySignals:
    """Test detection of ambiguity signals (Claude asked for clarification)."""

    def test_detects_askuserquestion_tool(self):
        """Should detect when Claude used AskUserQuestion tool."""
        messages = [
            make_message("user", "Fix the bug"),
            make_message(
                "assistant",
                "I need more information",
                tool_calls=[
                    ToolCall(
                        tool_name="AskUserQuestion",
                        tool_id="1",
                        input={"question": "Which file has the bug?"},
                    )
                ],
            ),
        ]
        session = make_session(messages)

        signals = detect_ambiguity_signals(session)

        assert len(signals) == 1
        assert signals[0].signal_type == "ambiguity"
        # The signal should point to the user message that caused ambiguity
        assert signals[0].message_index == 0

    def test_detects_clarifying_question_pattern(self):
        """Should detect when Claude asks clarifying questions."""
        messages = [
            make_message("user", "Make it better"),
            make_message("assistant", "Could you clarify what you mean by 'better'?"),
        ]
        session = make_session(messages)

        signals = detect_ambiguity_signals(session)

        assert len(signals) == 1
        assert signals[0].message_index == 0

    def test_no_signal_for_clear_prompts(self):
        """Should not flag clear prompts that Claude understood."""
        messages = [
            make_message("user", "Add a function called sum_numbers to math.py"),
            make_message("assistant", "I'll add that function now"),
        ]
        session = make_session(messages)

        signals = detect_ambiguity_signals(session)

        assert len(signals) == 0


class TestInefficiencySignals:
    """Test detection of inefficiency signals (high tool call count, repeated reads)."""

    def test_detects_high_tool_count_after_prompt(self):
        """Should detect when many tools are called after a single prompt."""
        messages = [
            make_message("user", "Fix the import error"),
            make_message(
                "assistant",
                "Let me investigate",
                tool_calls=[
                    ToolCall(tool_name="Read", tool_id=str(i), input={"file": f"file{i}.py"})
                    for i in range(8)  # Many reads = might indicate unclear prompt
                ],
            ),
        ]
        session = make_session(messages)

        signals = detect_inefficiency_signals(session)

        assert len(signals) == 1
        assert signals[0].signal_type == "inefficiency"
        assert signals[0].message_index == 0
        assert "high_tool_count" in signals[0].keywords

    def test_detects_repeated_file_reads(self):
        """Should detect when same file is read 3+ times."""
        messages = [
            make_message("user", "Update the config"),
            make_message(
                "assistant",
                "Reading config",
                tool_calls=[
                    ToolCall(tool_name="Read", tool_id="1", input={"file_path": "/config.py"}),
                ],
            ),
            make_message("user", "Hmm, try again"),
            make_message(
                "assistant",
                "Reading again",
                tool_calls=[
                    ToolCall(tool_name="Read", tool_id="2", input={"file_path": "/config.py"}),
                ],
            ),
            make_message("user", "Still not right"),
            make_message(
                "assistant",
                "One more time",
                tool_calls=[
                    ToolCall(tool_name="Read", tool_id="3", input={"file_path": "/config.py"}),
                ],
            ),
        ]
        session = make_session(messages)

        signals = detect_inefficiency_signals(session)

        assert len(signals) >= 1
        assert any("repeated_read" in s.keywords for s in signals)

    def test_no_signal_for_normal_tool_usage(self):
        """Should not flag normal tool usage patterns."""
        messages = [
            make_message("user", "Create a hello world program"),
            make_message(
                "assistant",
                "Creating file",
                tool_calls=[
                    ToolCall(tool_name="Write", tool_id="1", input={"file_path": "hello.py"}),
                ],
            ),
        ]
        session = make_session(messages)

        signals = detect_inefficiency_signals(session)

        assert len(signals) == 0


class TestDetectAllSignals:
    """Test the combined detection function."""

    def test_combines_all_signal_types(self):
        """Should detect signals of all types in a session."""
        messages = [
            make_message("user", "Fix it"),
            make_message(
                "assistant",
                "What do you want fixed?",
                tool_calls=[
                    ToolCall(tool_name="AskUserQuestion", tool_id="1", input={}),
                ],
            ),
            make_message("user", "No, I meant the login bug"),
            make_message("assistant", "I'll look at that"),
        ]
        session = make_session(messages)

        signals = detect_all_signals(session)

        signal_types = {s.signal_type for s in signals}
        # Should have both ambiguity (from AskUserQuestion) and correction (from "No")
        assert "ambiguity" in signal_types
        assert "correction" in signal_types

    def test_returns_signals_sorted_by_message_index(self):
        """Should return signals in message order."""
        messages = [
            make_message("user", "Do it wrong"),  # Might trigger correction later
            make_message("assistant", "Okay"),
            make_message("user", "No that's wrong"),
            make_message("assistant", "Let me fix"),
            make_message("user", "Actually, forget it"),
        ]
        session = make_session(messages)

        signals = detect_all_signals(session)

        indices = [s.message_index for s in signals]
        assert indices == sorted(indices)


class TestDetectedSignalModel:
    """Test the DetectedSignal dataclass."""

    def test_detected_signal_fields(self):
        """Should have all required fields."""
        signal = DetectedSignal(
            session_id="test",
            message_index=5,
            original_prompt="Fix it",
            signal_type="correction",
            keywords=["no", "wrong"],
        )

        assert signal.session_id == "test"
        assert signal.message_index == 5
        assert signal.original_prompt == "Fix it"
        assert signal.signal_type == "correction"
        assert signal.keywords == ["no", "wrong"]
