"""LLM integration for generating session summaries and analysis verification."""

import json
import os
from pathlib import Path
from typing import Optional

import httpx

from .models import SessionDetail

# Cache file location
CACHE_FILE = Path.home() / ".claude" / "ctx-summaries.json"


def _load_cache() -> dict[str, str]:
    """Load summary cache from disk."""
    if not CACHE_FILE.exists():
        return {}

    try:
        with open(CACHE_FILE, "r") as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError):
        return {}


def _save_cache(cache: dict[str, str]) -> None:
    """Save summary cache to disk."""
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(CACHE_FILE, "w") as f:
        json.dump(cache, f, indent=2)


def get_cached_summary(session_id: str) -> Optional[str]:
    """Get cached summary for a session."""
    cache = _load_cache()
    return cache.get(session_id)


def cache_summary(session_id: str, summary: str) -> None:
    """Cache a summary for a session."""
    cache = _load_cache()
    cache[session_id] = summary
    _save_cache(cache)


def _format_conversation_for_summary(session: SessionDetail) -> str:
    """Format conversation messages for summarization."""
    lines = []

    for msg in session.messages[:50]:  # Limit to first 50 messages
        role = "User" if msg.role == "user" else "Assistant"
        content = msg.content[:500]  # Truncate long messages

        if msg.tool_calls:
            tools = ", ".join(tc.tool_name for tc in msg.tool_calls)
            content += f"\n[Used tools: {tools}]"

        lines.append(f"{role}: {content}")

    return "\n\n".join(lines)


async def generate_summary_openai(
    session: SessionDetail,
    force_regenerate: bool = False,
) -> tuple[str, bool, Optional[str]]:
    """
    Generate a summary using OpenAI API.

    Returns: (summary, cached, error)
    """
    # Check cache first
    if not force_regenerate:
        cached = get_cached_summary(session.session_id)
        if cached:
            return (cached, True, None)

    # Check for API key
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return ("", False, "OPENAI_API_KEY not set")

    # Format conversation
    conversation = _format_conversation_for_summary(session)

    # Build prompt
    system_prompt = """You are a helpful assistant that summarizes Claude Code sessions.
Generate a concise 2-3 sentence summary of the conversation.
Focus on: what the user was trying to accomplish, what tools/actions were used, and the outcome.
Be specific about the project or feature being worked on if mentioned."""

    user_prompt = f"""Summarize this Claude Code session:

Project: {session.project}
Messages: {session.message_count}
Duration: {session.created_at} to {session.updated_at}

Conversation:
{conversation}"""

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
                    "max_tokens": 200,
                    "temperature": 0.7,
                },
            )

            if response.status_code != 200:
                error_detail = response.text[:200]
                return ("", False, f"OpenAI API error: {response.status_code} - {error_detail}")

            data = response.json()
            summary = data["choices"][0]["message"]["content"].strip()

            # Cache the result
            cache_summary(session.session_id, summary)

            return (summary, False, None)

    except httpx.TimeoutException:
        return ("", False, "Request timed out")
    except httpx.RequestError as e:
        return ("", False, f"Request error: {str(e)}")
    except (KeyError, IndexError) as e:
        return ("", False, f"Invalid response format: {str(e)}")


async def verify_correction(context: str) -> tuple[bool, Optional[str]]:
    """
    Verify if a user message is a correction of Claude's previous action.

    Uses LLM to determine if the keyword match is a real correction
    or a false positive.

    Args:
        context: Conversation context around the potential correction

    Returns: (is_correction, error)
    """
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return (False, "OPENAI_API_KEY not set")

    system_prompt = """You are analyzing a Claude Code conversation to detect user corrections.

A "correction" is when the user indicates Claude made a mistake or did something wrong:
- User explicitly says something is wrong/incorrect
- User redirects Claude from a mistaken approach
- User expresses frustration about repeated issues
- User asks Claude to undo or revert something

NOT a correction:
- User clarifying requirements (normal conversation)
- User adding new requirements
- User asking about alternatives for exploration
- User saying "no" to a question Claude asked

The target message is marked with >>> in the context.

Respond with ONLY "yes" or "no" - nothing else."""

    user_prompt = f"""Is the user message (marked with >>>) a correction of Claude's previous action?

Conversation context:
{context}

Answer (yes/no):"""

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
                    "max_tokens": 10,
                    "temperature": 0,
                },
            )

            if response.status_code != 200:
                error_detail = response.text[:200]
                return (False, f"OpenAI API error: {response.status_code} - {error_detail}")

            data = response.json()
            answer = data["choices"][0]["message"]["content"].strip().lower()

            return (answer == "yes", None)

    except httpx.TimeoutException:
        return (False, "Request timed out")
    except httpx.RequestError as e:
        return (False, f"Request error: {str(e)}")
    except (KeyError, IndexError) as e:
        return (False, f"Invalid response format: {str(e)}")
