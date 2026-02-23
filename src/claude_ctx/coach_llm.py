"""LLM analysis for Prompt Coach.

Generates improved prompts, explanations, and pattern detection
for flagged prompts using gpt-4o-mini.
"""

import json
import os
from dataclasses import dataclass
from typing import Optional

import httpx

from .coach_db import FlaggedPrompt


@dataclass
class PromptAnalysis:
    """Result of LLM analysis on a flagged prompt."""

    flagged_prompt_id: int
    improved_prompt: Optional[str] = None
    explanation: Optional[str] = None
    pattern_category: Optional[str] = None
    suggested_rule: Optional[str] = None


# Valid pattern categories
VALID_PATTERN_CATEGORIES = [
    "missing_context",
    "vague_goal",
    "missing_constraints",
    "implicit_assumptions",
]


def _build_analysis_prompt(
    prompt: FlaggedPrompt,
    project_context: str,
    outcome_signal: Optional[str] = None,
) -> tuple[str, str]:
    """Build the system and user prompts for LLM analysis.

    Returns: (system_prompt, user_prompt)
    """
    system_prompt = """You are an expert at analyzing prompts for AI coding assistants like Claude Code.
Your task is to identify why a prompt led to confusion or inefficiency and suggest improvements.

You must respond with valid JSON in this exact format:
{
    "improved_prompt": "The improved version of the prompt",
    "explanation": "Brief explanation of why the improvement is better",
    "pattern_category": "one of: missing_context, vague_goal, missing_constraints, implicit_assumptions",
    "suggested_rule": "Optional: a CLAUDE.md rule if this is a recurring pattern, or null"
}

Pattern categories:
- missing_context: Prompt lacks necessary background (file paths, error messages, etc.)
- vague_goal: The desired outcome is unclear or ambiguous
- missing_constraints: No specification of constraints (style, approach, scope)
- implicit_assumptions: Prompt assumes knowledge the AI doesn't have

Keep explanations concise (1-2 sentences). Suggested rules should be actionable guidelines."""

    outcome_text = outcome_signal or prompt.signal_type
    user_prompt = f"""Analyze this user prompt from a Claude Code session.

Original prompt: "{prompt.original_prompt}"
Context: User was working on {project_context}
Outcome: {outcome_text}

Provide your analysis as JSON."""

    return system_prompt, user_prompt


async def analyze_prompt(
    prompt: FlaggedPrompt,
    project_context: str,
    outcome_signal: Optional[str] = None,
) -> tuple[Optional[PromptAnalysis], Optional[str]]:
    """
    Analyze a single flagged prompt using LLM.

    Args:
        prompt: The flagged prompt to analyze
        project_context: Description of what the user was working on
        outcome_signal: Optional override for the outcome description

    Returns: (PromptAnalysis, error_message)
    """
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return (None, "OPENAI_API_KEY not set")

    system_prompt, user_prompt = _build_analysis_prompt(
        prompt, project_context, outcome_signal
    )

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                "https://api.openai.com/v1/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": "gpt-4o-mini",
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "max_tokens": 500,
                    "temperature": 0.3,
                    "response_format": {"type": "json_object"},
                },
            )

            if response.status_code != 200:
                error_detail = response.text[:200]
                return (
                    None,
                    f"OpenAI API error: {response.status_code} - {error_detail}",
                )

            data = response.json()
            content = data["choices"][0]["message"]["content"].strip()

            # Parse JSON response
            try:
                parsed = json.loads(content)
            except json.JSONDecodeError as e:
                return (None, f"Invalid JSON response from LLM: {e}")

            # Validate pattern category
            pattern_category = parsed.get("pattern_category")
            if pattern_category and pattern_category not in VALID_PATTERN_CATEGORIES:
                # Map to closest category or use default
                pattern_category = "missing_context"

            analysis = PromptAnalysis(
                flagged_prompt_id=prompt.id or 0,
                improved_prompt=parsed.get("improved_prompt"),
                explanation=parsed.get("explanation"),
                pattern_category=pattern_category,
                suggested_rule=parsed.get("suggested_rule"),
            )

            return (analysis, None)

    except httpx.TimeoutException:
        return (None, "Request timed out")
    except httpx.RequestError as e:
        return (None, f"Request error: {str(e)}")
    except (KeyError, IndexError) as e:
        return (None, f"Invalid response format: {str(e)}")


async def analyze_flagged_prompts(
    prompts: list[FlaggedPrompt],
    project_context: str,
) -> tuple[list[PromptAnalysis], list[str]]:
    """
    Analyze multiple flagged prompts.

    Processes prompts sequentially to avoid rate limits.

    Args:
        prompts: List of flagged prompts to analyze
        project_context: Description of what the user was working on

    Returns: (list of successful analyses, list of error messages)
    """
    analyses: list[PromptAnalysis] = []
    errors: list[str] = []

    for prompt in prompts:
        analysis, error = await analyze_prompt(prompt, project_context)

        if analysis:
            analyses.append(analysis)
        if error:
            errors.append(f"Prompt {prompt.id}: {error}")

    return analyses, errors


def aggregate_patterns(
    analyses: list[PromptAnalysis],
) -> dict[str, int]:
    """
    Count pattern occurrences across analyses.

    Args:
        analyses: List of prompt analyses

    Returns: Dict mapping pattern category to occurrence count
    """
    counts: dict[str, int] = {}

    for analysis in analyses:
        if analysis.pattern_category:
            counts[analysis.pattern_category] = counts.get(
                analysis.pattern_category, 0
            ) + 1

    return counts
