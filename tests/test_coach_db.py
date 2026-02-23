"""Tests for coach_db.py - SQLite database for Prompt Coach."""

import pytest
from pathlib import Path

from claude_ctx.coach_db import (
    CoachDB,
    FlaggedPrompt,
    Analysis,
    Feedback,
    Pattern,
)


class TestCoachDBSchema:
    """Test database initialization and schema."""

    def test_creates_database_file(self, temp_db_path: Path):
        """Database file should be created on initialization."""
        assert not temp_db_path.exists()
        db = CoachDB(temp_db_path)
        db.close()
        assert temp_db_path.exists()

    def test_creates_flagged_prompts_table(self, temp_db_path: Path):
        """Should create flagged_prompts table with correct schema."""
        db = CoachDB(temp_db_path)
        # Query sqlite_master to verify table exists
        cursor = db._conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='flagged_prompts'"
        )
        result = cursor.fetchone()
        db.close()

        assert result is not None
        schema = result[0].lower()
        # Verify key columns exist
        assert "session_id" in schema
        assert "message_index" in schema
        assert "original_prompt" in schema
        assert "signal_type" in schema

    def test_creates_analyses_table(self, temp_db_path: Path):
        """Should create analyses table with correct schema."""
        db = CoachDB(temp_db_path)
        cursor = db._conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='analyses'"
        )
        result = cursor.fetchone()
        db.close()

        assert result is not None
        schema = result[0].lower()
        assert "flagged_prompt_id" in schema
        assert "improved_prompt" in schema
        assert "explanation" in schema

    def test_creates_feedback_table(self, temp_db_path: Path):
        """Should create feedback table with correct schema."""
        db = CoachDB(temp_db_path)
        cursor = db._conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='feedback'"
        )
        result = cursor.fetchone()
        db.close()

        assert result is not None
        schema = result[0].lower()
        assert "analysis_id" in schema
        assert "helpful" in schema

    def test_creates_patterns_table(self, temp_db_path: Path):
        """Should create patterns table with correct schema."""
        db = CoachDB(temp_db_path)
        cursor = db._conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='patterns'"
        )
        result = cursor.fetchone()
        db.close()

        assert result is not None
        schema = result[0].lower()
        assert "category" in schema
        assert "description" in schema
        assert "occurrence_count" in schema


class TestFlaggedPromptsCRUD:
    """Test CRUD operations for flagged_prompts table."""

    def test_insert_flagged_prompt(self, temp_db_path: Path):
        """Should insert a flagged prompt and return its ID."""
        db = CoachDB(temp_db_path)

        prompt = FlaggedPrompt(
            session_id="test-session-123",
            message_index=5,
            original_prompt="No, that's not what I meant",
            signal_type="correction",
            signal_keywords=["no", "not what I meant"],
        )
        prompt_id = db.insert_flagged_prompt(prompt)
        db.close()

        assert prompt_id is not None
        assert prompt_id > 0

    def test_get_flagged_prompt_by_id(self, temp_db_path: Path):
        """Should retrieve a flagged prompt by ID."""
        db = CoachDB(temp_db_path)

        prompt = FlaggedPrompt(
            session_id="test-session-123",
            message_index=5,
            original_prompt="No, that's wrong",
            signal_type="correction",
            signal_keywords=["no", "wrong"],
        )
        prompt_id = db.insert_flagged_prompt(prompt)
        retrieved = db.get_flagged_prompt(prompt_id)
        db.close()

        assert retrieved is not None
        assert retrieved.session_id == "test-session-123"
        assert retrieved.message_index == 5
        assert retrieved.signal_type == "correction"

    def test_unique_constraint_session_message(self, temp_db_path: Path):
        """Should enforce unique constraint on (session_id, message_index)."""
        db = CoachDB(temp_db_path)

        prompt1 = FlaggedPrompt(
            session_id="test-session",
            message_index=5,
            original_prompt="First prompt",
            signal_type="correction",
        )
        prompt2 = FlaggedPrompt(
            session_id="test-session",
            message_index=5,  # Same session and index
            original_prompt="Second prompt",
            signal_type="ambiguity",
        )

        db.insert_flagged_prompt(prompt1)
        # Second insert should raise or return None
        result = db.insert_flagged_prompt(prompt2)
        db.close()

        assert result is None  # Indicates constraint violation

    def test_get_flagged_prompts_by_session(self, temp_db_path: Path):
        """Should retrieve all flagged prompts for a session."""
        db = CoachDB(temp_db_path)

        # Insert prompts for different sessions
        for i in range(3):
            db.insert_flagged_prompt(FlaggedPrompt(
                session_id="session-A",
                message_index=i,
                original_prompt=f"Prompt {i}",
                signal_type="correction",
            ))

        db.insert_flagged_prompt(FlaggedPrompt(
            session_id="session-B",
            message_index=0,
            original_prompt="Other prompt",
            signal_type="ambiguity",
        ))

        prompts = db.get_flagged_prompts_by_session("session-A")
        db.close()

        assert len(prompts) == 3
        assert all(p.session_id == "session-A" for p in prompts)


class TestAnalysesCRUD:
    """Test CRUD operations for analyses table."""

    def test_insert_analysis(self, temp_db_path: Path):
        """Should insert an analysis linked to a flagged prompt."""
        db = CoachDB(temp_db_path)

        # First create a flagged prompt
        prompt = FlaggedPrompt(
            session_id="test-session",
            message_index=0,
            original_prompt="Fix the bug",
            signal_type="ambiguity",
        )
        prompt_id = db.insert_flagged_prompt(prompt)

        # Insert analysis
        analysis = Analysis(
            flagged_prompt_id=prompt_id,
            improved_prompt="Fix the null pointer exception in user_auth.py line 42",
            explanation="Original prompt lacked specific context",
            pattern_category="missing_context",
            suggested_rule="Always specify file and line number for bugs",
        )
        analysis_id = db.insert_analysis(analysis)
        db.close()

        assert analysis_id is not None
        assert analysis_id > 0

    def test_get_analysis_by_prompt_id(self, temp_db_path: Path):
        """Should retrieve analysis by flagged prompt ID."""
        db = CoachDB(temp_db_path)

        prompt_id = db.insert_flagged_prompt(FlaggedPrompt(
            session_id="test-session",
            message_index=0,
            original_prompt="Test",
            signal_type="correction",
        ))

        analysis = Analysis(
            flagged_prompt_id=prompt_id,
            improved_prompt="Better prompt",
            explanation="Why it's better",
            pattern_category="vague_goal",
        )
        db.insert_analysis(analysis)

        retrieved = db.get_analysis_by_prompt(prompt_id)
        db.close()

        assert retrieved is not None
        assert retrieved.improved_prompt == "Better prompt"
        assert retrieved.pattern_category == "vague_goal"


class TestFeedbackCRUD:
    """Test CRUD operations for feedback table."""

    def test_insert_feedback(self, temp_db_path: Path):
        """Should insert feedback for an analysis."""
        db = CoachDB(temp_db_path)

        # Create prompt and analysis
        prompt_id = db.insert_flagged_prompt(FlaggedPrompt(
            session_id="test-session",
            message_index=0,
            original_prompt="Test",
            signal_type="correction",
        ))
        analysis_id = db.insert_analysis(Analysis(
            flagged_prompt_id=prompt_id,
            improved_prompt="Better",
            explanation="Reason",
        ))

        # Insert feedback
        feedback = Feedback(
            analysis_id=analysis_id,
            helpful=True,
        )
        feedback_id = db.insert_feedback(feedback)
        db.close()

        assert feedback_id is not None
        assert feedback_id > 0


class TestPatternsCRUD:
    """Test CRUD operations for patterns table."""

    def test_insert_pattern(self, temp_db_path: Path):
        """Should insert a new pattern."""
        db = CoachDB(temp_db_path)

        pattern = Pattern(
            category="missing_context",
            description="User did not provide file paths when reporting bugs",
            occurrence_count=1,
            example_prompt_ids=[1, 2, 3],
        )
        pattern_id = db.insert_pattern(pattern)
        db.close()

        assert pattern_id is not None
        assert pattern_id > 0

    def test_increment_pattern_count(self, temp_db_path: Path):
        """Should increment occurrence count for existing pattern."""
        db = CoachDB(temp_db_path)

        pattern = Pattern(
            category="missing_context",
            description="Missing file paths",
            occurrence_count=1,
        )
        pattern_id = db.insert_pattern(pattern)

        # Increment count
        db.increment_pattern_count(pattern_id, example_prompt_id=5)

        retrieved = db.get_pattern(pattern_id)
        db.close()

        assert retrieved.occurrence_count == 2
        assert 5 in retrieved.example_prompt_ids

    def test_get_all_patterns(self, temp_db_path: Path):
        """Should retrieve all patterns ordered by occurrence count."""
        db = CoachDB(temp_db_path)

        db.insert_pattern(Pattern(
            category="cat_a",
            description="A",
            occurrence_count=5,
        ))
        db.insert_pattern(Pattern(
            category="cat_b",
            description="B",
            occurrence_count=10,
        ))
        db.insert_pattern(Pattern(
            category="cat_c",
            description="C",
            occurrence_count=3,
        ))

        patterns = db.get_all_patterns()
        db.close()

        assert len(patterns) == 3
        # Should be ordered by occurrence_count descending
        assert patterns[0].occurrence_count == 10
        assert patterns[1].occurrence_count == 5
        assert patterns[2].occurrence_count == 3


class TestContextManager:
    """Test database context manager behavior."""

    def test_context_manager_auto_closes(self, temp_db_path: Path):
        """Should auto-close connection when used as context manager."""
        with CoachDB(temp_db_path) as db:
            db.insert_flagged_prompt(FlaggedPrompt(
                session_id="test",
                message_index=0,
                original_prompt="test",
                signal_type="correction",
            ))
        # Connection should be closed, file should still exist
        assert temp_db_path.exists()
