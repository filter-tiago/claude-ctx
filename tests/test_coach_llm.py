"""Tests for Coach LLM analysis module."""

import pytest
from unittest.mock import patch, AsyncMock, MagicMock
from datetime import datetime
from pathlib import Path
import tempfile
import json

from claude_ctx.coach_llm import (
    PromptAnalysis,
    analyze_prompt,
    analyze_flagged_prompts,
)
from claude_ctx.coach_db import FlaggedPrompt, Analysis, CoachDB


@pytest.fixture
def sample_flagged_prompt():
    """Create a sample flagged prompt."""
    return FlaggedPrompt(
        id=1,
        session_id="test-session",
        message_index=5,
        original_prompt="fix the tests",
        signal_type="ambiguity",
        signal_keywords=["clarifying_question"],
    )


@pytest.fixture
def temp_db_path():
    """Create a temporary database path for testing."""
    with tempfile.TemporaryDirectory() as d:
        yield Path(d) / "test_coach.db"


class TestPromptAnalysisDataclass:
    """Test the PromptAnalysis dataclass."""

    def test_creates_prompt_analysis(self):
        """Should create a PromptAnalysis with all fields."""
        analysis = PromptAnalysis(
            flagged_prompt_id=1,
            improved_prompt="Fix the failing jest tests in src/api/user.test.ts",
            explanation="Specifying the test file lets Claude focus immediately",
            pattern_category="missing_context",
            suggested_rule="When asking to fix tests, specify the file path",
        )
        assert analysis.flagged_prompt_id == 1
        assert analysis.improved_prompt is not None
        assert analysis.pattern_category == "missing_context"

    def test_pattern_categories_are_valid(self):
        """Pattern categories should be one of the known types."""
        valid_categories = [
            "missing_context",
            "vague_goal",
            "missing_constraints",
            "implicit_assumptions",
        ]
        analysis = PromptAnalysis(
            flagged_prompt_id=1,
            improved_prompt="Better prompt",
            explanation="Why it's better",
            pattern_category="missing_context",
            suggested_rule=None,
        )
        assert analysis.pattern_category in valid_categories


class TestAnalyzePrompt:
    """Test the analyze_prompt function."""

    @pytest.mark.asyncio
    async def test_returns_analysis_on_success(self, sample_flagged_prompt):
        """Should return PromptAnalysis when API call succeeds."""
        mock_response = {
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "improved_prompt": "Fix the failing jest tests in src/api/user.test.ts",
                        "explanation": "Specifying the test file lets Claude focus immediately",
                        "pattern_category": "missing_context",
                        "suggested_rule": "When asking to fix tests, specify the file path",
                    })
                }
            }]
        }

        with patch("claude_ctx.coach_llm.httpx.AsyncClient") as mock_client:
            mock_instance = AsyncMock()
            mock_instance.post.return_value = MagicMock(
                status_code=200,
                json=lambda: mock_response,
            )
            mock_client.return_value.__aenter__.return_value = mock_instance

            with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
                result, error = await analyze_prompt(
                    sample_flagged_prompt,
                    project_context="testing",
                )

        assert error is None
        assert result is not None
        assert result.improved_prompt is not None
        assert result.pattern_category == "missing_context"

    @pytest.mark.asyncio
    async def test_returns_error_when_no_api_key(self, sample_flagged_prompt):
        """Should return error when OPENAI_API_KEY is not set."""
        with patch.dict("os.environ", {}, clear=True):
            # Ensure no API key is set
            import os
            if "OPENAI_API_KEY" in os.environ:
                del os.environ["OPENAI_API_KEY"]

            result, error = await analyze_prompt(
                sample_flagged_prompt,
                project_context="testing",
            )

        assert result is None
        assert error is not None
        assert "API" in error.upper() or "key" in error.lower()

    @pytest.mark.asyncio
    async def test_handles_api_error(self, sample_flagged_prompt):
        """Should return error when API returns non-200 status."""
        with patch("claude_ctx.coach_llm.httpx.AsyncClient") as mock_client:
            mock_instance = AsyncMock()
            mock_instance.post.return_value = MagicMock(
                status_code=500,
                text="Internal Server Error",
            )
            mock_client.return_value.__aenter__.return_value = mock_instance

            with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
                result, error = await analyze_prompt(
                    sample_flagged_prompt,
                    project_context="testing",
                )

        assert result is None
        assert error is not None
        assert "500" in error or "error" in error.lower()

    @pytest.mark.asyncio
    async def test_handles_timeout(self, sample_flagged_prompt):
        """Should return error on timeout."""
        import httpx

        with patch("claude_ctx.coach_llm.httpx.AsyncClient") as mock_client:
            mock_instance = AsyncMock()
            mock_instance.post.side_effect = httpx.TimeoutException("Timeout")
            mock_client.return_value.__aenter__.return_value = mock_instance

            with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
                result, error = await analyze_prompt(
                    sample_flagged_prompt,
                    project_context="testing",
                )

        assert result is None
        assert error is not None
        assert "timed out" in error.lower()

    @pytest.mark.asyncio
    async def test_handles_invalid_json_response(self, sample_flagged_prompt):
        """Should handle when LLM returns non-JSON response."""
        mock_response = {
            "choices": [{
                "message": {
                    "content": "This is not valid JSON"
                }
            }]
        }

        with patch("claude_ctx.coach_llm.httpx.AsyncClient") as mock_client:
            mock_instance = AsyncMock()
            mock_instance.post.return_value = MagicMock(
                status_code=200,
                json=lambda: mock_response,
            )
            mock_client.return_value.__aenter__.return_value = mock_instance

            with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
                result, error = await analyze_prompt(
                    sample_flagged_prompt,
                    project_context="testing",
                )

        assert result is None
        assert error is not None


class TestAnalyzeFlaggedPrompts:
    """Test the analyze_flagged_prompts batch function."""

    @pytest.fixture
    def multiple_flagged_prompts(self):
        """Create multiple flagged prompts for batch testing."""
        return [
            FlaggedPrompt(
                id=1,
                session_id="test-session",
                message_index=1,
                original_prompt="fix the tests",
                signal_type="ambiguity",
                signal_keywords=["clarifying_question"],
            ),
            FlaggedPrompt(
                id=2,
                session_id="test-session",
                message_index=3,
                original_prompt="change it",
                signal_type="ambiguity",
                signal_keywords=["clarifying_question"],
            ),
        ]

    @pytest.mark.asyncio
    async def test_returns_analyses_list(self, multiple_flagged_prompts):
        """Should return a list of analyses for each prompt."""
        mock_response = {
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "improved_prompt": "Better prompt",
                        "explanation": "Why it's better",
                        "pattern_category": "missing_context",
                        "suggested_rule": None,
                    })
                }
            }]
        }

        with patch("claude_ctx.coach_llm.httpx.AsyncClient") as mock_client:
            mock_instance = AsyncMock()
            mock_instance.post.return_value = MagicMock(
                status_code=200,
                json=lambda: mock_response,
            )
            mock_client.return_value.__aenter__.return_value = mock_instance

            with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
                analyses, errors = await analyze_flagged_prompts(
                    multiple_flagged_prompts,
                    project_context="testing",
                )

        assert len(analyses) == 2
        assert all(a.improved_prompt is not None for a in analyses)

    @pytest.mark.asyncio
    async def test_returns_partial_results_on_some_failures(
        self, multiple_flagged_prompts
    ):
        """Should return successful analyses even if some fail."""
        call_count = 0

        async def mock_post(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                return MagicMock(
                    status_code=200,
                    json=lambda: {
                        "choices": [{
                            "message": {
                                "content": json.dumps({
                                    "improved_prompt": "Better prompt",
                                    "explanation": "Why it's better",
                                    "pattern_category": "missing_context",
                                    "suggested_rule": None,
                                })
                            }
                        }]
                    },
                )
            else:
                return MagicMock(
                    status_code=500,
                    text="Error",
                )

        with patch("claude_ctx.coach_llm.httpx.AsyncClient") as mock_client:
            mock_instance = AsyncMock()
            mock_instance.post = mock_post
            mock_client.return_value.__aenter__.return_value = mock_instance

            with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
                analyses, errors = await analyze_flagged_prompts(
                    multiple_flagged_prompts,
                    project_context="testing",
                )

        assert len(analyses) == 1
        assert len(errors) == 1

    @pytest.mark.asyncio
    async def test_aggregates_patterns(self, multiple_flagged_prompts):
        """Should count pattern occurrences across analyses."""
        mock_response = {
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "improved_prompt": "Better prompt",
                        "explanation": "Why it's better",
                        "pattern_category": "missing_context",
                        "suggested_rule": None,
                    })
                }
            }]
        }

        with patch("claude_ctx.coach_llm.httpx.AsyncClient") as mock_client:
            mock_instance = AsyncMock()
            mock_instance.post.return_value = MagicMock(
                status_code=200,
                json=lambda: mock_response,
            )
            mock_client.return_value.__aenter__.return_value = mock_instance

            with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
                analyses, _ = await analyze_flagged_prompts(
                    multiple_flagged_prompts,
                    project_context="testing",
                )

        # Both should have the same pattern, so count should be 2
        pattern_counts = {}
        for a in analyses:
            if a.pattern_category:
                pattern_counts[a.pattern_category] = (
                    pattern_counts.get(a.pattern_category, 0) + 1
                )
        assert pattern_counts.get("missing_context", 0) == 2


class TestLLMPromptTemplate:
    """Test that the LLM prompt follows the expected format."""

    @pytest.mark.asyncio
    async def test_prompt_includes_required_elements(self, sample_flagged_prompt):
        """The LLM prompt should include all required elements."""
        captured_request = None

        async def capture_request(*args, **kwargs):
            nonlocal captured_request
            captured_request = kwargs.get("json", {})
            return MagicMock(
                status_code=200,
                json=lambda: {
                    "choices": [{
                        "message": {
                            "content": json.dumps({
                                "improved_prompt": "Better",
                                "explanation": "Why",
                                "pattern_category": "missing_context",
                                "suggested_rule": None,
                            })
                        }
                    }]
                },
            )

        with patch("claude_ctx.coach_llm.httpx.AsyncClient") as mock_client:
            mock_instance = AsyncMock()
            mock_instance.post = capture_request
            mock_client.return_value.__aenter__.return_value = mock_instance

            with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
                await analyze_prompt(
                    sample_flagged_prompt,
                    project_context="testing",
                    outcome_signal="correction",
                )

        # Check the prompt contains required elements
        assert captured_request is not None
        messages = captured_request.get("messages", [])
        user_message = next(
            (m["content"] for m in messages if m["role"] == "user"), ""
        )

        assert sample_flagged_prompt.original_prompt in user_message
        assert "testing" in user_message  # project context
        assert "correction" in user_message.lower()  # outcome signal

    @pytest.mark.asyncio
    async def test_uses_gpt4o_mini_model(self, sample_flagged_prompt):
        """Should use gpt-4o-mini model."""
        captured_request = None

        async def capture_request(*args, **kwargs):
            nonlocal captured_request
            captured_request = kwargs.get("json", {})
            return MagicMock(
                status_code=200,
                json=lambda: {
                    "choices": [{
                        "message": {
                            "content": json.dumps({
                                "improved_prompt": "Better",
                                "explanation": "Why",
                                "pattern_category": "missing_context",
                                "suggested_rule": None,
                            })
                        }
                    }]
                },
            )

        with patch("claude_ctx.coach_llm.httpx.AsyncClient") as mock_client:
            mock_instance = AsyncMock()
            mock_instance.post = capture_request
            mock_client.return_value.__aenter__.return_value = mock_instance

            with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
                await analyze_prompt(sample_flagged_prompt, project_context="test")

        assert captured_request is not None
        assert captured_request.get("model") == "gpt-4o-mini"
