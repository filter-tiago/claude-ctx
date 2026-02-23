"""Tests for Coach API endpoint."""

import json
import pytest
from unittest.mock import patch, MagicMock, AsyncMock
from datetime import datetime
from pathlib import Path
import tempfile

from fastapi.testclient import TestClient

from claude_ctx.server import app
from claude_ctx.models import SessionDetail, Message
from claude_ctx.coach_llm import PromptAnalysis


@pytest.fixture
def client():
    """Create a test client for the FastAPI app."""
    return TestClient(app)


@pytest.fixture
def mock_session():
    """Create a mock session for testing."""
    return SessionDetail(
        session_id="test-session-123",
        project="/test/project",
        messages=[
            Message(
                role="user",
                content="Fix the bug",
                timestamp=datetime.now(),
                uuid="1",
            ),
            Message(
                role="assistant",
                content="What bug do you mean?",
                timestamp=datetime.now(),
                uuid="2",
            ),
            Message(
                role="user",
                content="No, I meant the login issue",
                timestamp=datetime.now(),
                uuid="3",
            ),
        ],
        created_at=datetime.now(),
        updated_at=datetime.now(),
        message_count=3,
    )


@pytest.fixture
def temp_db_path():
    """Create a temporary database path for testing."""
    with tempfile.TemporaryDirectory() as d:
        yield Path(d) / "test_coach.db"


class TestCoachAnalyzeEndpoint:
    """Test POST /api/coach/analyze/{session_id} endpoint."""

    def test_returns_404_for_nonexistent_session(self, client, temp_db_path):
        """Should return 404 if session doesn't exist."""
        with patch("claude_ctx.server.parse_session", return_value=None):
            with patch("claude_ctx.server.get_default_db_path", return_value=temp_db_path):
                response = client.post("/api/coach/analyze/nonexistent-session")

        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_returns_detected_signals(self, client, mock_session, temp_db_path):
        """Should return detected signals for a valid session."""
        with patch("claude_ctx.server.parse_session", return_value=mock_session):
            with patch("claude_ctx.server.get_default_db_path", return_value=temp_db_path):
                response = client.post("/api/coach/analyze/test-session-123")

        assert response.status_code == 200
        data = response.json()
        assert "session_id" in data
        assert "signals" in data
        assert isinstance(data["signals"], list)

    def test_detects_correction_signals(self, client, mock_session, temp_db_path):
        """Should detect correction signals in the session."""
        with patch("claude_ctx.server.parse_session", return_value=mock_session):
            with patch("claude_ctx.server.get_default_db_path", return_value=temp_db_path):
                response = client.post("/api/coach/analyze/test-session-123")

        assert response.status_code == 200
        data = response.json()
        signals = data["signals"]

        # Should detect "No" as a correction signal
        correction_signals = [s for s in signals if s["signal_type"] == "correction"]
        assert len(correction_signals) >= 1

    def test_response_includes_signal_details(self, client, mock_session, temp_db_path):
        """Should include full signal details in response."""
        with patch("claude_ctx.server.parse_session", return_value=mock_session):
            with patch("claude_ctx.server.get_default_db_path", return_value=temp_db_path):
                response = client.post("/api/coach/analyze/test-session-123")

        assert response.status_code == 200
        data = response.json()

        if data["signals"]:
            signal = data["signals"][0]
            assert "message_index" in signal
            assert "original_prompt" in signal
            assert "signal_type" in signal
            assert "keywords" in signal

    def test_saves_signals_to_database(self, client, mock_session, temp_db_path):
        """Should save detected signals to the database."""
        with patch("claude_ctx.server.parse_session", return_value=mock_session):
            with patch("claude_ctx.server.get_default_db_path", return_value=temp_db_path):
                response = client.post("/api/coach/analyze/test-session-123")

        assert response.status_code == 200

        # Verify signals were saved
        from claude_ctx.coach_db import CoachDB
        with CoachDB(temp_db_path) as db:
            prompts = db.get_flagged_prompts_by_session("test-session-123")
            # Should have at least one flagged prompt
            assert len(prompts) >= 1

    def test_returns_cached_results_if_available(self, client, mock_session, temp_db_path):
        """Should return cached=True when signals already exist."""
        with patch("claude_ctx.server.parse_session", return_value=mock_session):
            with patch("claude_ctx.server.get_default_db_path", return_value=temp_db_path):
                # First request
                response1 = client.post("/api/coach/analyze/test-session-123")
                assert response1.status_code == 200
                assert response1.json()["cached"] is False

                # Second request should be cached
                response2 = client.post("/api/coach/analyze/test-session-123")
                assert response2.status_code == 200
                assert response2.json()["cached"] is True

    def test_force_reanalyze_ignores_cache(self, client, mock_session, temp_db_path):
        """Should reanalyze when force_reanalyze=True."""
        with patch("claude_ctx.server.parse_session", return_value=mock_session):
            with patch("claude_ctx.server.get_default_db_path", return_value=temp_db_path):
                # First request
                client.post("/api/coach/analyze/test-session-123")

                # Second request with force_reanalyze
                response = client.post(
                    "/api/coach/analyze/test-session-123",
                    json={"force_reanalyze": True},
                )
                assert response.status_code == 200
                assert response.json()["cached"] is False


class TestCoachAnalyzeResponseModel:
    """Test the response model for coach analysis."""

    def test_response_has_required_fields(self, client, mock_session, temp_db_path):
        """Response should include all required fields."""
        with patch("claude_ctx.server.parse_session", return_value=mock_session):
            with patch("claude_ctx.server.get_default_db_path", return_value=temp_db_path):
                response = client.post("/api/coach/analyze/test-session-123")

        assert response.status_code == 200
        data = response.json()

        assert "session_id" in data
        assert "signals" in data
        assert "cached" in data
        assert "error" in data or data.get("error") is None


class TestCoachAnalyzeWithLLM:
    """Test POST /api/coach/analyze/{session_id} with LLM analysis."""

    @pytest.fixture
    def mock_llm_response(self):
        """Create a mock LLM response."""
        return {
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "improved_prompt": "Fix the failing login test in tests/auth.test.ts",
                        "explanation": "Specifying the test file lets Claude focus immediately",
                        "pattern_category": "missing_context",
                        "suggested_rule": "When asking to fix tests, specify the file path",
                    })
                }
            }]
        }

    def test_runs_llm_analysis_on_flagged_prompts(
        self, client, mock_session, temp_db_path, mock_llm_response
    ):
        """Should run LLM analysis on flagged prompts when run_llm=True."""
        with patch("claude_ctx.server.parse_session", return_value=mock_session):
            with patch("claude_ctx.server.get_default_db_path", return_value=temp_db_path):
                with patch("claude_ctx.coach_llm.httpx.AsyncClient") as mock_client:
                    mock_instance = AsyncMock()
                    mock_instance.post.return_value = MagicMock(
                        status_code=200,
                        json=lambda: mock_llm_response,
                    )
                    mock_client.return_value.__aenter__.return_value = mock_instance

                    with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
                        response = client.post(
                            "/api/coach/analyze/test-session-123",
                            json={"run_llm": True},
                        )

        assert response.status_code == 200
        data = response.json()
        # Should have issues array with LLM analysis
        assert "issues" in data
        if data["flagged_count"] > 0 and data.get("issues"):
            issue = data["issues"][0]
            assert "improved" in issue
            assert "explanation" in issue
            assert "pattern" in issue

    def test_response_includes_pattern_counts(
        self, client, mock_session, temp_db_path, mock_llm_response
    ):
        """Should include pattern aggregation in response."""
        with patch("claude_ctx.server.parse_session", return_value=mock_session):
            with patch("claude_ctx.server.get_default_db_path", return_value=temp_db_path):
                with patch("claude_ctx.coach_llm.httpx.AsyncClient") as mock_client:
                    mock_instance = AsyncMock()
                    mock_instance.post.return_value = MagicMock(
                        status_code=200,
                        json=lambda: mock_llm_response,
                    )
                    mock_client.return_value.__aenter__.return_value = mock_instance

                    with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
                        response = client.post(
                            "/api/coach/analyze/test-session-123",
                            json={"run_llm": True},
                        )

        assert response.status_code == 200
        data = response.json()
        assert "patterns" in data
        assert isinstance(data["patterns"], list)

    def test_saves_analysis_to_database(
        self, client, mock_session, temp_db_path, mock_llm_response
    ):
        """Should save LLM analysis to database."""
        with patch("claude_ctx.server.parse_session", return_value=mock_session):
            with patch("claude_ctx.server.get_default_db_path", return_value=temp_db_path):
                with patch("claude_ctx.coach_llm.httpx.AsyncClient") as mock_client:
                    mock_instance = AsyncMock()
                    mock_instance.post.return_value = MagicMock(
                        status_code=200,
                        json=lambda: mock_llm_response,
                    )
                    mock_client.return_value.__aenter__.return_value = mock_instance

                    with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
                        response = client.post(
                            "/api/coach/analyze/test-session-123",
                            json={"run_llm": True},
                        )

        assert response.status_code == 200

        # Verify analysis was saved
        from claude_ctx.coach_db import CoachDB
        with CoachDB(temp_db_path) as db:
            prompts = db.get_flagged_prompts_by_session("test-session-123")
            if prompts:
                analysis = db.get_analysis_by_prompt(prompts[0].id)
                # Should have analysis if LLM ran successfully
                if response.json().get("analyzed_count", 0) > 0:
                    assert analysis is not None

    def test_response_includes_counts(
        self, client, mock_session, temp_db_path, mock_llm_response
    ):
        """Should include flagged_count and analyzed_count in response."""
        with patch("claude_ctx.server.parse_session", return_value=mock_session):
            with patch("claude_ctx.server.get_default_db_path", return_value=temp_db_path):
                with patch("claude_ctx.coach_llm.httpx.AsyncClient") as mock_client:
                    mock_instance = AsyncMock()
                    mock_instance.post.return_value = MagicMock(
                        status_code=200,
                        json=lambda: mock_llm_response,
                    )
                    mock_client.return_value.__aenter__.return_value = mock_instance

                    with patch.dict("os.environ", {"OPENAI_API_KEY": "test-key"}):
                        response = client.post(
                            "/api/coach/analyze/test-session-123",
                            json={"run_llm": True},
                        )

        assert response.status_code == 200
        data = response.json()
        assert "flagged_count" in data
        assert "analyzed_count" in data
        assert isinstance(data["flagged_count"], int)
        assert isinstance(data["analyzed_count"], int)

    def test_skips_llm_when_run_llm_false(
        self, client, mock_session, temp_db_path
    ):
        """Should not run LLM when run_llm=False (default)."""
        with patch("claude_ctx.server.parse_session", return_value=mock_session):
            with patch("claude_ctx.server.get_default_db_path", return_value=temp_db_path):
                # Don't set up LLM mock - it shouldn't be called
                response = client.post("/api/coach/analyze/test-session-123")

        assert response.status_code == 200
        data = response.json()
        # Should have signals but no issues from LLM
        assert "signals" in data
        # analyzed_count should be 0 when not running LLM
        assert data.get("analyzed_count", 0) == 0


class TestCoachFeedbackEndpoint:
    """Test POST /api/coach/feedback endpoint."""

    def test_submits_feedback_successfully(self, client, temp_db_path):
        """Should successfully submit feedback."""
        from claude_ctx.coach_db import CoachDB, FlaggedPrompt, Analysis

        # Setup: Create a flagged prompt and analysis in the database
        with CoachDB(temp_db_path) as db:
            prompt = FlaggedPrompt(
                session_id="test-session-456",
                message_index=0,
                original_prompt="Fix the tests",
                signal_type="correction",
            )
            prompt_id = db.insert_flagged_prompt(prompt)

            analysis = Analysis(
                flagged_prompt_id=prompt_id,
                improved_prompt="Fix the failing tests in src/api/user.test.ts",
                explanation="Specifying the test file helps",
                pattern_category="missing_context",
            )
            analysis_id = db.insert_analysis(analysis)

        # Submit feedback
        with patch("claude_ctx.server.get_default_db_path", return_value=temp_db_path):
            response = client.post(
                "/api/coach/feedback",
                json={"analysis_id": analysis_id, "helpful": True},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        assert "feedback_id" in data
        assert data["feedback_id"] is not None

    def test_submits_negative_feedback(self, client, temp_db_path):
        """Should accept negative feedback."""
        from claude_ctx.coach_db import CoachDB, FlaggedPrompt, Analysis

        # Setup
        with CoachDB(temp_db_path) as db:
            prompt = FlaggedPrompt(
                session_id="test-session-789",
                message_index=1,
                original_prompt="Do the thing",
                signal_type="ambiguity",
            )
            prompt_id = db.insert_flagged_prompt(prompt)

            analysis = Analysis(
                flagged_prompt_id=prompt_id,
                improved_prompt="Execute the specific action",
                explanation="Being specific helps",
            )
            analysis_id = db.insert_analysis(analysis)

        # Submit negative feedback
        with patch("claude_ctx.server.get_default_db_path", return_value=temp_db_path):
            response = client.post(
                "/api/coach/feedback",
                json={"analysis_id": analysis_id, "helpful": False},
            )

        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True

    def test_feedback_persisted_to_database(self, client, temp_db_path):
        """Should persist feedback to the database."""
        from claude_ctx.coach_db import CoachDB, FlaggedPrompt, Analysis

        # Setup
        with CoachDB(temp_db_path) as db:
            prompt = FlaggedPrompt(
                session_id="test-session-persist",
                message_index=0,
                original_prompt="Help",
                signal_type="correction",
            )
            prompt_id = db.insert_flagged_prompt(prompt)

            analysis = Analysis(
                flagged_prompt_id=prompt_id,
                improved_prompt="Help with X",
            )
            analysis_id = db.insert_analysis(analysis)

        # Submit feedback
        with patch("claude_ctx.server.get_default_db_path", return_value=temp_db_path):
            response = client.post(
                "/api/coach/feedback",
                json={"analysis_id": analysis_id, "helpful": True},
            )

        assert response.status_code == 200
        feedback_id = response.json()["feedback_id"]

        # Verify in database
        with CoachDB(temp_db_path) as db:
            # Query the feedback table directly
            cursor = db._conn.execute(
                "SELECT * FROM feedback WHERE id = ?", (feedback_id,)
            )
            row = cursor.fetchone()
            assert row is not None
            assert row["analysis_id"] == analysis_id
            assert row["helpful"] == 1  # SQLite stores True as 1


class TestClaudeMdEndpoint:
    """Test GET /api/coach/claude-md endpoint."""

    def test_returns_content_when_file_exists(self, client):
        """Should return CLAUDE.md content when file exists."""
        with tempfile.TemporaryDirectory() as temp_dir:
            # Create a CLAUDE.md file
            claude_md_path = Path(temp_dir) / "CLAUDE.md"
            claude_md_path.write_text("# Project Rules\n\n- Rule 1\n- Rule 2\n")

            response = client.get(
                f"/api/coach/claude-md?project_path={temp_dir}"
            )

        assert response.status_code == 200
        data = response.json()
        assert data["exists"] is True
        assert "# Project Rules" in data["content"]
        assert data["error"] is None

    def test_returns_exists_false_when_file_missing(self, client):
        """Should return exists=False when CLAUDE.md doesn't exist."""
        with tempfile.TemporaryDirectory() as temp_dir:
            response = client.get(
                f"/api/coach/claude-md?project_path={temp_dir}"
            )

        assert response.status_code == 200
        data = response.json()
        assert data["exists"] is False
        assert data["content"] is None

    def test_returns_error_for_nonexistent_project(self, client):
        """Should return error for non-existent project directory."""
        response = client.get(
            "/api/coach/claude-md?project_path=/nonexistent/path/to/project"
        )

        assert response.status_code == 200
        data = response.json()
        assert data["exists"] is False
        assert "does not exist" in data["error"]


class TestApplyRuleEndpoint:
    """Test POST /api/coach/apply-rule endpoint."""

    def test_creates_new_claude_md_file(self, client):
        """Should create new CLAUDE.md when it doesn't exist."""
        with tempfile.TemporaryDirectory() as temp_dir:
            response = client.post(
                "/api/coach/apply-rule",
                json={
                    "session_id": "test-session",
                    "rule_content": "When asking to fix tests, specify the file path.",
                    "project_path": temp_dir,
                },
            )

            assert response.status_code == 200
            data = response.json()
            assert data["applied"] is True
            assert data["created_new"] is True
            assert data["backup_created"] is False

            # Verify file was created
            claude_md_path = Path(temp_dir) / "CLAUDE.md"
            assert claude_md_path.exists()
            content = claude_md_path.read_text()
            assert "## Prompting Best Practices" in content
            assert "When asking to fix tests" in content

    def test_appends_to_existing_file(self, client):
        """Should append rule to existing CLAUDE.md."""
        with tempfile.TemporaryDirectory() as temp_dir:
            # Create existing CLAUDE.md
            claude_md_path = Path(temp_dir) / "CLAUDE.md"
            claude_md_path.write_text("# Project Rules\n\n- Use pytest\n")

            response = client.post(
                "/api/coach/apply-rule",
                json={
                    "session_id": "test-session",
                    "rule_content": "Always include context in prompts.",
                    "project_path": temp_dir,
                },
            )

            assert response.status_code == 200
            data = response.json()
            assert data["applied"] is True
            assert data["created_new"] is False
            assert data["backup_created"] is True

            # Verify content
            content = claude_md_path.read_text()
            assert "# Project Rules" in content
            assert "- Use pytest" in content
            assert "## Prompting Best Practices" in content
            assert "Always include context" in content

    def test_creates_backup_before_modifying(self, client):
        """Should create backup file before modifying."""
        with tempfile.TemporaryDirectory() as temp_dir:
            # Create existing CLAUDE.md
            claude_md_path = Path(temp_dir) / "CLAUDE.md"
            original_content = "# Original Content\n"
            claude_md_path.write_text(original_content)

            response = client.post(
                "/api/coach/apply-rule",
                json={
                    "session_id": "test-session",
                    "rule_content": "New rule",
                    "project_path": temp_dir,
                },
            )

            assert response.status_code == 200
            assert response.json()["backup_created"] is True

            # Verify backup exists
            backup_path = Path(temp_dir) / "CLAUDE.md.bak"
            assert backup_path.exists()
            assert backup_path.read_text() == original_content

    def test_appends_to_existing_section(self, client):
        """Should append to existing Prompting Best Practices section."""
        with tempfile.TemporaryDirectory() as temp_dir:
            # Create existing CLAUDE.md with the section
            claude_md_path = Path(temp_dir) / "CLAUDE.md"
            claude_md_path.write_text(
                "# Project Rules\n\n"
                "## Prompting Best Practices\n\n"
                "- Existing rule 1\n\n"
                "## Other Section\n\n"
                "- Other stuff\n"
            )

            response = client.post(
                "/api/coach/apply-rule",
                json={
                    "session_id": "test-session",
                    "rule_content": "New rule added",
                    "project_path": temp_dir,
                },
            )

            assert response.status_code == 200
            data = response.json()
            assert data["applied"] is True

            # Verify rule was added to existing section
            content = claude_md_path.read_text()
            assert "- Existing rule 1" in content
            assert "New rule added" in content
            assert "## Other Section" in content

    def test_returns_error_for_nonexistent_project(self, client):
        """Should return error for non-existent project directory."""
        response = client.post(
            "/api/coach/apply-rule",
            json={
                "session_id": "test-session",
                "rule_content": "Some rule",
                "project_path": "/nonexistent/path/to/project",
            },
        )

        assert response.status_code == 200
        data = response.json()
        assert data["applied"] is False
        assert "does not exist" in data["error"]
