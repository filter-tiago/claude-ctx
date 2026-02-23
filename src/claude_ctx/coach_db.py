"""SQLite database for Prompt Coach feature.

Stores flagged prompts, LLM analyses, user feedback, and aggregated patterns.
Location: ~/.claude/coach.db
"""

import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional


@dataclass
class FlaggedPrompt:
    """A prompt flagged for analysis."""

    session_id: str
    message_index: int
    original_prompt: str
    signal_type: str  # 'correction', 'ambiguity', 'inefficiency'
    signal_keywords: list[str] = field(default_factory=list)
    analyzed_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class Analysis:
    """LLM analysis result for a flagged prompt."""

    flagged_prompt_id: int
    improved_prompt: Optional[str] = None
    explanation: Optional[str] = None
    pattern_category: Optional[str] = None
    suggested_rule: Optional[str] = None
    created_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class Feedback:
    """User feedback on an analysis."""

    analysis_id: int
    helpful: bool
    created_at: Optional[datetime] = None
    id: Optional[int] = None


@dataclass
class Pattern:
    """Aggregated pattern from multiple flagged prompts."""

    category: str
    description: str
    occurrence_count: int = 1
    example_prompt_ids: list[int] = field(default_factory=list)
    updated_at: Optional[datetime] = None
    id: Optional[int] = None


def get_default_db_path() -> Path:
    """Get the default database path."""
    return Path.home() / ".claude" / "coach.db"


class CoachDB:
    """SQLite database manager for Prompt Coach."""

    def __init__(self, db_path: Optional[Path] = None):
        """Initialize database connection and create schema if needed."""
        self._path = db_path or get_default_db_path()
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self._path)
        self._conn.row_factory = sqlite3.Row
        self._create_schema()

    def _create_schema(self) -> None:
        """Create database tables if they don't exist."""
        self._conn.executescript("""
            -- Flagged prompts from analysis
            CREATE TABLE IF NOT EXISTS flagged_prompts (
                id INTEGER PRIMARY KEY,
                session_id TEXT NOT NULL,
                message_index INTEGER NOT NULL,
                original_prompt TEXT NOT NULL,
                signal_type TEXT NOT NULL,
                signal_keywords TEXT,
                analyzed_at TIMESTAMP,
                UNIQUE(session_id, message_index)
            );

            -- LLM analysis results
            CREATE TABLE IF NOT EXISTS analyses (
                id INTEGER PRIMARY KEY,
                flagged_prompt_id INTEGER REFERENCES flagged_prompts(id),
                improved_prompt TEXT,
                explanation TEXT,
                pattern_category TEXT,
                suggested_rule TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            -- User feedback
            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY,
                analysis_id INTEGER REFERENCES analyses(id),
                helpful BOOLEAN,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            -- Aggregated patterns
            CREATE TABLE IF NOT EXISTS patterns (
                id INTEGER PRIMARY KEY,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                occurrence_count INTEGER DEFAULT 1,
                example_prompt_ids TEXT,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            -- Create indexes for common queries
            CREATE INDEX IF NOT EXISTS idx_flagged_session ON flagged_prompts(session_id);
            CREATE INDEX IF NOT EXISTS idx_analyses_prompt ON analyses(flagged_prompt_id);
            CREATE INDEX IF NOT EXISTS idx_feedback_analysis ON feedback(analysis_id);
            CREATE INDEX IF NOT EXISTS idx_patterns_category ON patterns(category);
        """)
        self._conn.commit()

    def close(self) -> None:
        """Close the database connection."""
        self._conn.close()

    def __enter__(self) -> "CoachDB":
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    # ==================== Flagged Prompts CRUD ====================

    def insert_flagged_prompt(self, prompt: FlaggedPrompt) -> Optional[int]:
        """Insert a flagged prompt. Returns ID or None if constraint violated."""
        try:
            cursor = self._conn.execute(
                """
                INSERT INTO flagged_prompts
                    (session_id, message_index, original_prompt, signal_type, signal_keywords, analyzed_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    prompt.session_id,
                    prompt.message_index,
                    prompt.original_prompt,
                    prompt.signal_type,
                    json.dumps(prompt.signal_keywords) if prompt.signal_keywords else None,
                    prompt.analyzed_at.isoformat() if prompt.analyzed_at else None,
                ),
            )
            self._conn.commit()
            return cursor.lastrowid
        except sqlite3.IntegrityError:
            return None

    def get_flagged_prompt(self, prompt_id: int) -> Optional[FlaggedPrompt]:
        """Get a flagged prompt by ID."""
        cursor = self._conn.execute(
            "SELECT * FROM flagged_prompts WHERE id = ?", (prompt_id,)
        )
        row = cursor.fetchone()
        if not row:
            return None
        return self._row_to_flagged_prompt(row)

    def get_flagged_prompts_by_session(self, session_id: str) -> list[FlaggedPrompt]:
        """Get all flagged prompts for a session."""
        cursor = self._conn.execute(
            "SELECT * FROM flagged_prompts WHERE session_id = ? ORDER BY message_index",
            (session_id,),
        )
        return [self._row_to_flagged_prompt(row) for row in cursor.fetchall()]

    def _row_to_flagged_prompt(self, row: sqlite3.Row) -> FlaggedPrompt:
        """Convert a database row to FlaggedPrompt."""
        keywords = json.loads(row["signal_keywords"]) if row["signal_keywords"] else []
        analyzed_at = None
        if row["analyzed_at"]:
            analyzed_at = datetime.fromisoformat(row["analyzed_at"])
        return FlaggedPrompt(
            id=row["id"],
            session_id=row["session_id"],
            message_index=row["message_index"],
            original_prompt=row["original_prompt"],
            signal_type=row["signal_type"],
            signal_keywords=keywords,
            analyzed_at=analyzed_at,
        )

    # ==================== Analyses CRUD ====================

    def insert_analysis(self, analysis: Analysis) -> Optional[int]:
        """Insert an analysis. Returns ID."""
        cursor = self._conn.execute(
            """
            INSERT INTO analyses
                (flagged_prompt_id, improved_prompt, explanation, pattern_category, suggested_rule)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                analysis.flagged_prompt_id,
                analysis.improved_prompt,
                analysis.explanation,
                analysis.pattern_category,
                analysis.suggested_rule,
            ),
        )
        self._conn.commit()
        return cursor.lastrowid

    def get_analysis_by_prompt(self, prompt_id: int) -> Optional[Analysis]:
        """Get analysis for a flagged prompt."""
        cursor = self._conn.execute(
            "SELECT * FROM analyses WHERE flagged_prompt_id = ?", (prompt_id,)
        )
        row = cursor.fetchone()
        if not row:
            return None
        return self._row_to_analysis(row)

    def _row_to_analysis(self, row: sqlite3.Row) -> Analysis:
        """Convert a database row to Analysis."""
        created_at = None
        if row["created_at"]:
            created_at = datetime.fromisoformat(row["created_at"])
        return Analysis(
            id=row["id"],
            flagged_prompt_id=row["flagged_prompt_id"],
            improved_prompt=row["improved_prompt"],
            explanation=row["explanation"],
            pattern_category=row["pattern_category"],
            suggested_rule=row["suggested_rule"],
            created_at=created_at,
        )

    # ==================== Feedback CRUD ====================

    def insert_feedback(self, feedback: Feedback) -> Optional[int]:
        """Insert feedback. Returns ID."""
        cursor = self._conn.execute(
            "INSERT INTO feedback (analysis_id, helpful) VALUES (?, ?)",
            (feedback.analysis_id, feedback.helpful),
        )
        self._conn.commit()
        return cursor.lastrowid

    # ==================== Patterns CRUD ====================

    def insert_pattern(self, pattern: Pattern) -> Optional[int]:
        """Insert a new pattern. Returns ID."""
        cursor = self._conn.execute(
            """
            INSERT INTO patterns (category, description, occurrence_count, example_prompt_ids)
            VALUES (?, ?, ?, ?)
            """,
            (
                pattern.category,
                pattern.description,
                pattern.occurrence_count,
                json.dumps(pattern.example_prompt_ids) if pattern.example_prompt_ids else None,
            ),
        )
        self._conn.commit()
        return cursor.lastrowid

    def get_pattern(self, pattern_id: int) -> Optional[Pattern]:
        """Get a pattern by ID."""
        cursor = self._conn.execute(
            "SELECT * FROM patterns WHERE id = ?", (pattern_id,)
        )
        row = cursor.fetchone()
        if not row:
            return None
        return self._row_to_pattern(row)

    def increment_pattern_count(
        self, pattern_id: int, example_prompt_id: Optional[int] = None
    ) -> None:
        """Increment occurrence count for a pattern."""
        # Get current example_prompt_ids
        pattern = self.get_pattern(pattern_id)
        if not pattern:
            return

        new_ids = pattern.example_prompt_ids or []
        if example_prompt_id and example_prompt_id not in new_ids:
            new_ids.append(example_prompt_id)

        self._conn.execute(
            """
            UPDATE patterns
            SET occurrence_count = occurrence_count + 1,
                example_prompt_ids = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (json.dumps(new_ids), pattern_id),
        )
        self._conn.commit()

    def get_all_patterns(self) -> list[Pattern]:
        """Get all patterns ordered by occurrence count descending."""
        cursor = self._conn.execute(
            "SELECT * FROM patterns ORDER BY occurrence_count DESC"
        )
        return [self._row_to_pattern(row) for row in cursor.fetchall()]

    def _row_to_pattern(self, row: sqlite3.Row) -> Pattern:
        """Convert a database row to Pattern."""
        example_ids = json.loads(row["example_prompt_ids"]) if row["example_prompt_ids"] else []
        updated_at = None
        if row["updated_at"]:
            updated_at = datetime.fromisoformat(row["updated_at"])
        return Pattern(
            id=row["id"],
            category=row["category"],
            description=row["description"],
            occurrence_count=row["occurrence_count"],
            example_prompt_ids=example_ids,
            updated_at=updated_at,
        )
