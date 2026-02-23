"""FastAPI server for Claude Code Context Manager."""

from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException

# Load .env file from project root
load_dotenv(Path(__file__).parent.parent.parent / ".env")
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .analyzer import detect_patterns
from .cache import cache_analysis, get_cached_analysis, update_skills_generated
from .coach_db import CoachDB, FlaggedPrompt, Analysis, Feedback, get_default_db_path
from .coach_detector import detect_all_signals
from .coach_llm import analyze_flagged_prompts, aggregate_patterns
from .llm import generate_summary_openai, verify_correction
from .models import (
    AnalyzeRequest,
    AnalyzeResponse,
    ApplyRuleRequest,
    ApplyRuleResponse,
    ClaudeMdResponse,
    CoachAnalyzeRequest,
    CoachAnalyzeResponse,
    CoachFeedbackRequest,
    CoachFeedbackResponse,
    CoachIssue,
    CoachPatternCount,
    CoachSignal,
    PatternResult,
    ProjectListResponse,
    SessionDetailResponse,
    SessionListResponse,
    SkillConflict,
    SkillCreateRequest,
    SkillCreateResponse,
    StatsResponse,
    SummaryRequest,
    SummaryResponse,
)
from .parsers import parse_history, parse_projects, parse_session, parse_stats
from .parsers.session import list_all_sessions
from .skills import create_skill, extract_skill_name_from_content

app = FastAPI(
    title="Claude Code Context Manager",
    description="Web dashboard for monitoring Claude Code sessions",
    version="0.2.0",
)

# Add CORS middleware for development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/sessions")
async def get_sessions(
    search: str = "",
    project: Optional[str] = None,
    include_agents: bool = False,
) -> SessionListResponse:
    """
    Get all individual sessions.

    Optionally filter by search term or project.
    """
    sessions = list_all_sessions(
        project_filter=project,
        search=search if search else None,
        include_agents=include_agents,
    )

    return SessionListResponse(sessions=sessions, total=len(sessions))


@app.get("/api/sessions/{session_id}")
async def get_session_detail(session_id: str) -> SessionDetailResponse:
    """Get full session details including all messages."""
    session = parse_session(session_id)

    if not session:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found")

    return SessionDetailResponse(session=session)


@app.post("/api/sessions/{session_id}/summary")
async def generate_session_summary(
    session_id: str,
    request: SummaryRequest = SummaryRequest(),
) -> SummaryResponse:
    """Generate or retrieve a cached summary for a session."""
    session = parse_session(session_id)

    if not session:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found")

    summary, cached, error = await generate_summary_openai(
        session,
        force_regenerate=request.force_regenerate,
    )

    return SummaryResponse(
        session_id=session.session_id,
        summary=summary,
        cached=cached,
        error=error,
    )


@app.post("/api/sessions/{session_id}/analyze")
async def analyze_session(
    session_id: str,
    request: AnalyzeRequest = AnalyzeRequest(),
) -> AnalyzeResponse:
    """
    Analyze a session for patterns where things went wrong.

    Detects:
    - User corrections (keyword matching + optional LLM verification)
    - Rework patterns (file edited 3+ times)

    Results are cached in ~/.claude/ctx-analysis.json.
    """
    # Check cache first (unless force reanalyze)
    if not request.force_reanalyze:
        cached = get_cached_analysis(session_id)
        if cached:
            return AnalyzeResponse(
                session_id=session_id,
                patterns=[PatternResult(**p) for p in cached["patterns"]],
                cached=True,
            )

    # Parse session
    session = parse_session(session_id)

    if not session:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found")

    # Detect patterns
    raw_patterns = detect_patterns(session)

    # Optionally verify user corrections with LLM
    patterns: list[PatternResult] = []
    verification_error = None

    for p in raw_patterns:
        # Convert to PatternResult
        pattern = PatternResult(
            id=p.id,
            type=p.type,  # type: ignore
            description=p.description,
            conversation_turn=p.conversation_turn,
            confidence=p.confidence,
            user_message=p.user_message,
            assistant_message=p.assistant_message,
        )

        # Verify user corrections with LLM if requested
        if request.verify_with_llm and p.type == "user_correction":
            is_correction, error = await verify_correction(p.context)

            if error:
                verification_error = error
                # Keep pattern with keyword_match confidence
            elif is_correction:
                pattern.confidence = "verified"
                patterns.append(pattern)
            # If not a correction, skip this pattern (false positive)
        else:
            patterns.append(pattern)

    # Cache results
    patterns_data = [p.model_dump() for p in patterns]
    cache_analysis(session_id, patterns_data)

    return AnalyzeResponse(
        session_id=session_id,
        patterns=patterns,
        cached=False,
        error=verification_error,
    )


@app.post("/api/skills/create")
async def create_skill_endpoint(request: SkillCreateRequest) -> SkillCreateResponse:
    """
    Create a skill file from analysis.

    Creates skill at:
    - Project scope: {project_path}/.claude/skills/{skill_name}/SKILL.md
    - Global scope: ~/.claude/skills/{skill_name}/SKILL.md

    Handles conflicts by returning existing content for merge UI.
    """
    # Validate project path for project-scoped skills
    if request.scope == "project":
        if not request.project_path:
            raise HTTPException(
                status_code=400,
                detail="project_path required for project-scoped skills",
            )
        # Check if project path exists
        from pathlib import Path
        if not Path(request.project_path).exists():
            raise HTTPException(
                status_code=400,
                detail=f"Project path does not exist: {request.project_path}",
            )

    # Extract skill name if not provided or auto-detect from content
    skill_name = request.skill_name
    if not skill_name:
        skill_name = extract_skill_name_from_content(request.skill_content)
        if not skill_name:
            raise HTTPException(
                status_code=400,
                detail="Could not determine skill name from content. Please provide skill_name.",
            )

    # Create the skill
    result = create_skill(
        skill_name=skill_name,
        content=request.skill_content,
        scope=request.scope,
        project_path=request.project_path,
        overwrite=request.overwrite,
    )

    # Handle conflict
    if result.conflict:
        return SkillCreateResponse(
            created=False,
            path=result.path,
            conflict=SkillConflict(existing_content=result.existing_content or ""),
        )

    # Handle error
    if result.error:
        return SkillCreateResponse(
            created=False,
            path=result.path,
            error=result.error,
        )

    # Success - update cache to track which skills were generated
    if result.created:
        update_skills_generated(request.session_id, skill_name)

    return SkillCreateResponse(
        created=result.created,
        path=result.path,
        merged=result.merged,
    )


@app.post("/api/coach/analyze/{session_id}")
async def coach_analyze_session(
    session_id: str,
    request: CoachAnalyzeRequest = CoachAnalyzeRequest(),
) -> CoachAnalyzeResponse:
    """
    Analyze a session for prompt coaching signals.

    Detects:
    - Correction signals (user corrected Claude's understanding)
    - Ambiguity signals (Claude asked for clarification)
    - Inefficiency signals (high tool count, repeated file reads)

    If run_llm=True, also runs LLM analysis on flagged prompts to generate
    improved prompts, explanations, and pattern suggestions.

    Results are stored in ~/.claude/coach.db for later analysis.
    """
    # Parse session first
    session = parse_session(session_id)

    if not session:
        raise HTTPException(status_code=404, detail=f"Session {session_id} not found")

    # Check for cached results (unless force reanalyze)
    db_path = get_default_db_path()
    with CoachDB(db_path) as db:
        existing = db.get_flagged_prompts_by_session(session_id)

        if existing and not request.force_reanalyze:
            # Return cached results with LLM data if available
            signals = [
                CoachSignal(
                    message_index=p.message_index,
                    original_prompt=p.original_prompt,
                    signal_type=p.signal_type,
                    keywords=p.signal_keywords,
                )
                for p in existing
            ]

            # Fetch cached LLM analyses if any
            issues: list[CoachIssue] = []
            pattern_counts: dict[str, int] = {}
            for p in existing:
                if p.id:
                    analysis = db.get_analysis_by_prompt(p.id)
                    if analysis:
                        issues.append(CoachIssue(
                            id=p.id,
                            turn=p.message_index,
                            original=p.original_prompt,
                            improved=analysis.improved_prompt,
                            explanation=analysis.explanation,
                            pattern=analysis.pattern_category,
                            suggested_rule=analysis.suggested_rule,
                        ))
                        if analysis.pattern_category:
                            pattern_counts[analysis.pattern_category] = (
                                pattern_counts.get(analysis.pattern_category, 0) + 1
                            )

            return CoachAnalyzeResponse(
                session_id=session_id,
                signals=signals,
                cached=True,
                flagged_count=len(existing),
                analyzed_count=len(issues),
                patterns=[
                    CoachPatternCount(category=cat, count=cnt)
                    for cat, cnt in pattern_counts.items()
                ],
                issues=issues,
            )

        # Detect signals using heuristics
        detected = detect_all_signals(session)

        # Save to database (clear existing first if force reanalyze)
        # For now, we'll just try to insert and ignore duplicates
        saved_prompts: list[FlaggedPrompt] = []
        for signal in detected:
            prompt = FlaggedPrompt(
                session_id=signal.session_id,
                message_index=signal.message_index,
                original_prompt=signal.original_prompt,
                signal_type=signal.signal_type,
                signal_keywords=signal.keywords,
            )
            prompt_id = db.insert_flagged_prompt(prompt)
            if prompt_id:
                prompt.id = prompt_id
                saved_prompts.append(prompt)
            else:
                # Already exists, fetch it
                existing_prompts = db.get_flagged_prompts_by_session(session_id)
                for ep in existing_prompts:
                    if ep.message_index == signal.message_index:
                        saved_prompts.append(ep)
                        break

        # Convert to response model
        signals = [
            CoachSignal(
                message_index=s.message_index,
                original_prompt=s.original_prompt,
                signal_type=s.signal_type,
                keywords=s.keywords,
            )
            for s in detected
        ]

        # Run LLM analysis if requested
        issues: list[CoachIssue] = []
        patterns: list[CoachPatternCount] = []
        analyzed_count = 0

        if request.run_llm and saved_prompts:
            project_context = session.project or "unknown project"
            analyses, _errors = await analyze_flagged_prompts(
                saved_prompts,
                project_context=project_context,
            )

            # Save analyses to database and build response
            for analysis in analyses:
                # Save to database
                db.insert_analysis(Analysis(
                    flagged_prompt_id=analysis.flagged_prompt_id,
                    improved_prompt=analysis.improved_prompt,
                    explanation=analysis.explanation,
                    pattern_category=analysis.pattern_category,
                    suggested_rule=analysis.suggested_rule,
                ))

                # Find the corresponding prompt for the issue
                prompt = next(
                    (p for p in saved_prompts if p.id == analysis.flagged_prompt_id),
                    None,
                )
                if prompt:
                    issues.append(CoachIssue(
                        id=prompt.id or 0,
                        turn=prompt.message_index,
                        original=prompt.original_prompt,
                        improved=analysis.improved_prompt,
                        explanation=analysis.explanation,
                        pattern=analysis.pattern_category,
                        suggested_rule=analysis.suggested_rule,
                    ))

            analyzed_count = len(analyses)

            # Aggregate patterns
            pattern_counts = aggregate_patterns(analyses)
            patterns = [
                CoachPatternCount(category=cat, count=cnt)
                for cat, cnt in pattern_counts.items()
            ]

        return CoachAnalyzeResponse(
            session_id=session_id,
            signals=signals,
            cached=False,
            flagged_count=len(detected),
            analyzed_count=analyzed_count,
            patterns=patterns,
            issues=issues,
        )


@app.post("/api/coach/feedback")
async def submit_coach_feedback(
    request: CoachFeedbackRequest,
) -> CoachFeedbackResponse:
    """
    Submit feedback on an analysis.

    Stores user's thumbs up/down on a coach analysis to track
    which suggestions are helpful.
    """
    db_path = get_default_db_path()
    with CoachDB(db_path) as db:
        feedback = Feedback(
            analysis_id=request.analysis_id,
            helpful=request.helpful,
        )
        feedback_id = db.insert_feedback(feedback)

        if feedback_id:
            return CoachFeedbackResponse(
                success=True,
                feedback_id=feedback_id,
            )
        else:
            return CoachFeedbackResponse(
                success=False,
                error="Failed to save feedback",
            )


@app.get("/api/coach/claude-md")
async def get_claude_md(project_path: str) -> ClaudeMdResponse:
    """
    Get the contents of CLAUDE.md from a project.

    Returns the current content of the project's CLAUDE.md file
    for preview in the merge UI.
    """
    project_dir = Path(project_path)
    claude_md_path = project_dir / "CLAUDE.md"

    if not project_dir.exists():
        return ClaudeMdResponse(
            exists=False,
            path=str(claude_md_path),
            error=f"Project directory does not exist: {project_path}",
        )

    if not claude_md_path.exists():
        return ClaudeMdResponse(
            exists=False,
            path=str(claude_md_path),
            content=None,
        )

    try:
        content = claude_md_path.read_text(encoding="utf-8")
        return ClaudeMdResponse(
            exists=True,
            path=str(claude_md_path),
            content=content,
        )
    except Exception as e:
        return ClaudeMdResponse(
            exists=True,
            path=str(claude_md_path),
            error=f"Failed to read CLAUDE.md: {e}",
        )


@app.post("/api/coach/apply-rule")
async def apply_rule_to_claude_md(request: ApplyRuleRequest) -> ApplyRuleResponse:
    """
    Apply a suggested rule to CLAUDE.md.

    Creates or updates the project's CLAUDE.md file with the suggested rule.
    Creates a backup (.bak) before modifying existing files.

    The rule is added to a "## Prompting Best Practices" section,
    which is created if it doesn't exist.
    """
    import shutil
    from datetime import datetime as dt

    project_dir = Path(request.project_path)
    claude_md_path = project_dir / "CLAUDE.md"

    if not project_dir.exists():
        return ApplyRuleResponse(
            applied=False,
            claude_md_path=str(claude_md_path),
            error=f"Project directory does not exist: {request.project_path}",
        )

    # Section header for prompting rules
    section_header = "## Prompting Best Practices"
    rule_content = request.rule_content.strip()

    try:
        backup_created = False
        created_new = False

        if claude_md_path.exists():
            # Create backup before modifying
            backup_path = claude_md_path.with_suffix(".md.bak")
            shutil.copy2(claude_md_path, backup_path)
            backup_created = True

            # Read existing content
            existing_content = claude_md_path.read_text(encoding="utf-8")

            # Check if section already exists
            if section_header in existing_content:
                # Find the section and append to it
                # Split on the section header
                parts = existing_content.split(section_header, 1)
                before_section = parts[0]
                after_header = parts[1] if len(parts) > 1 else ""

                # Find where the next ## section starts (if any)
                next_section_match = None
                lines = after_header.split("\n")
                insert_index = len(lines)

                for i, line in enumerate(lines):
                    if line.startswith("## ") and i > 0:
                        insert_index = i
                        break

                # Insert rule before the next section (or at end)
                lines_before = lines[:insert_index]
                lines_after = lines[insert_index:]

                # Add the rule with proper spacing
                new_rule = f"\n{rule_content}\n"
                new_section_content = "".join([
                    "\n".join(lines_before).rstrip(),
                    new_rule,
                    "\n" + "\n".join(lines_after) if lines_after else "",
                ])

                new_content = before_section + section_header + new_section_content
            else:
                # Add new section at the end
                new_content = existing_content.rstrip() + f"\n\n{section_header}\n\n{rule_content}\n"
        else:
            # Create new CLAUDE.md file
            created_new = True
            new_content = f"# Project Rules\n\n{section_header}\n\n{rule_content}\n"

        # Write the updated content
        claude_md_path.write_text(new_content, encoding="utf-8")

        return ApplyRuleResponse(
            applied=True,
            claude_md_path=str(claude_md_path),
            backup_created=backup_created,
            created_new=created_new,
        )

    except PermissionError:
        return ApplyRuleResponse(
            applied=False,
            claude_md_path=str(claude_md_path),
            error="Permission denied: Cannot write to CLAUDE.md",
        )
    except Exception as e:
        return ApplyRuleResponse(
            applied=False,
            claude_md_path=str(claude_md_path),
            error=f"Failed to apply rule: {e}",
        )


@app.get("/api/projects")
async def get_projects() -> ProjectListResponse:
    """Get all projects with session statistics."""
    projects = parse_projects()

    return ProjectListResponse(projects=projects, total=len(projects))


@app.get("/api/projects/sessions")
async def get_project_sessions(project_path: str):
    """
    Get list of session IDs for a specific project.

    Returns session files sorted by modification time (most recent first).
    """
    from .parsers.projects import _encode_path
    from .parsers.session import get_projects_dir

    # Encode the project path to find the directory
    encoded = _encode_path(project_path)
    project_dir = get_projects_dir() / encoded

    if not project_dir.exists():
        raise HTTPException(status_code=404, detail="Project not found")

    # List session files sorted by mtime
    sessions = []
    for session_file in project_dir.glob("*.jsonl"):
        session_id = session_file.stem
        mtime = session_file.stat().st_mtime
        sessions.append({
            "session_id": session_id,
            "modified_at": mtime,
        })

    # Sort by most recent first
    sessions.sort(key=lambda s: s["modified_at"], reverse=True)

    return {"project": project_path, "sessions": sessions}


@app.get("/api/stats")
async def get_stats() -> StatsResponse:
    """Get overall statistics."""
    stats = parse_stats()

    # Calculate total output tokens across all models
    total_output_tokens = sum(usage.output_tokens for usage in stats.model_usage.values())

    return StatsResponse(
        total_sessions=stats.total_sessions,
        total_messages=stats.total_messages,
        total_output_tokens=total_output_tokens,
        models=list(stats.model_usage.keys()),
    )


@app.get("/api/stats/daily")
async def get_daily_stats():
    """Get daily activity for charts."""
    stats = parse_stats()

    return {
        "daily_activity": [
            {
                "date": day.date,
                "message_count": day.message_count,
                "session_count": day.session_count,
            }
            for day in stats.daily_activity
        ]
    }


# Mount static files for the frontend (with cache busting in dev)
static_dir = Path(__file__).parent.parent.parent / "static"


@app.get("/static/{file_path:path}")
async def serve_static(file_path: str):
    """Serve static files with no-cache headers for development."""
    from fastapi.responses import Response

    full_path = static_dir / file_path
    if not full_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    content = full_path.read_bytes()
    content_type = "text/css" if file_path.endswith(".css") else \
                   "application/javascript" if file_path.endswith(".js") else \
                   "text/html"

    return Response(
        content=content,
        media_type=content_type,
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


@app.get("/")
async def index():
    """Serve the main dashboard."""
    index_path = static_dir / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return {"message": "Claude Code Context Manager API", "docs": "/docs"}
