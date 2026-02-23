"""CLI for Claude Code Context Manager."""

import asyncio
import webbrowser
from datetime import datetime
from time import sleep
from typing import Optional

import click
import uvicorn

from .llm import generate_summary_openai, get_cached_summary
from .parsers import parse_history, parse_projects, parse_session


def _format_relative_time(dt: datetime) -> str:
    """Format datetime as relative time string."""
    now = datetime.now(dt.tzinfo) if dt.tzinfo else datetime.now()
    diff = now - dt
    seconds = diff.total_seconds()

    if seconds < 60:
        return "just now"
    elif seconds < 3600:
        mins = int(seconds / 60)
        return f"{mins}m ago"
    elif seconds < 86400:
        hours = int(seconds / 3600)
        return f"{hours}h ago"
    elif seconds < 604800:
        days = int(seconds / 86400)
        return f"{days}d ago"
    else:
        return dt.strftime("%Y-%m-%d")


def _shorten_path(path: str, max_len: int = 50) -> str:
    """Shorten a path for display."""
    if len(path) <= max_len:
        return path
    return "..." + path[-(max_len - 3):]


@click.group()
@click.version_option()
def main():
    """Claude Code Context Manager - Web dashboard for monitoring sessions."""
    pass


@main.command()
@click.option("--port", "-p", default=8899, help="Port to run the server on")
@click.option("--host", "-h", default="127.0.0.1", help="Host to bind to")
@click.option("--no-browser", is_flag=True, help="Don't open browser automatically")
def serve(port: int, host: str, no_browser: bool):
    """Start the web dashboard server."""
    url = f"http://{host}:{port}"

    click.echo(f"Starting Claude Code Context Manager at {url}")

    if not no_browser:
        # Open browser after a short delay to let server start
        import threading

        def open_browser():
            sleep(1)
            webbrowser.open(url)

        threading.Thread(target=open_browser, daemon=True).start()

    uvicorn.run(
        "claude_ctx.server:app",
        host=host,
        port=port,
        reload=False,
        log_level="info",
    )


@main.command("list")
@click.option("--project", "-p", default=None, help="Filter by project name")
@click.option("--limit", "-n", default=20, help="Maximum number of sessions to show")
@click.option("--verbose", "-v", is_flag=True, help="Show more details")
def list_sessions(project: Optional[str], limit: int, verbose: bool):
    """List recent Claude Code sessions."""
    sessions = parse_history()

    if project:
        project_lower = project.lower()
        sessions = [s for s in sessions if project_lower in s.project.lower()]

    sessions = sessions[:limit]

    if not sessions:
        click.echo("No sessions found.")
        return

    # Print header
    click.echo()
    click.echo(click.style("Recent Claude Code Sessions", bold=True))
    click.echo("-" * 80)

    for session in sessions:
        # Format project path
        project_display = _shorten_path(session.project, 45)

        # Format time
        time_display = _format_relative_time(session.timestamp)

        # Format prompt (truncate)
        prompt = session.last_prompt[:60].replace("\n", " ")
        if len(session.last_prompt) > 60:
            prompt += "..."

        # Print session info
        click.echo()
        click.echo(click.style(project_display, fg="cyan"))
        click.echo(f"  {prompt}")
        click.echo(
            click.style(f"  {time_display}", fg="bright_black")
            + click.style(f" | {session.session_count} prompts", fg="bright_black")
        )

        if verbose:
            # Try to show cached summary
            # Note: We don't have session_id in SessionSummary, so skip this for now
            pass

    click.echo()
    click.echo(f"Showing {len(sessions)} sessions")


@main.command("projects")
@click.option("--limit", "-n", default=20, help="Maximum number of projects to show")
def list_projects(limit: int):
    """List all projects with session counts."""
    projects = parse_projects()[:limit]

    if not projects:
        click.echo("No projects found.")
        return

    click.echo()
    click.echo(click.style("Claude Code Projects", bold=True))
    click.echo("-" * 80)

    for proj in projects:
        time_display = _format_relative_time(proj.last_activity)

        click.echo()
        click.echo(click.style(proj.display_name, fg="cyan"))
        click.echo(
            click.style(f"  {proj.session_count} sessions", fg="white")
            + click.style(f" | {proj.total_messages} messages", fg="white")
            + click.style(f" | {time_display}", fg="bright_black")
        )

    click.echo()
    click.echo(f"Showing {len(projects)} projects")


@main.command("summary")
@click.argument("session_id")
@click.option("--regenerate", "-r", is_flag=True, help="Force regenerate summary")
def show_summary(session_id: str, regenerate: bool):
    """Show or generate summary for a session."""
    session = parse_session(session_id)

    if not session:
        click.echo(click.style(f"Session {session_id} not found", fg="red"))
        raise SystemExit(1)

    click.echo()
    click.echo(click.style("Session Summary", bold=True))
    click.echo("-" * 60)
    click.echo(f"ID: {session.session_id}")
    click.echo(f"Project: {session.project}")
    click.echo(f"Messages: {session.message_count}")
    click.echo(f"Created: {session.created_at}")
    click.echo(f"Updated: {session.updated_at}")

    if session.slug:
        click.echo(f"Slug: {session.slug}")

    click.echo()

    # Check for cached summary first
    if not regenerate:
        cached = get_cached_summary(session.session_id)
        if cached:
            click.echo(click.style("Summary (cached):", fg="green"))
            click.echo(cached)
            return

    # Generate new summary
    click.echo("Generating summary...")

    async def _generate():
        return await generate_summary_openai(session, force_regenerate=regenerate)

    summary, cached, error = asyncio.run(_generate())

    if error:
        click.echo(click.style(f"Error: {error}", fg="red"))
        raise SystemExit(1)

    status = "(cached)" if cached else "(generated)"
    click.echo(click.style(f"Summary {status}:", fg="green"))
    click.echo(summary)


@main.command("view")
@click.argument("session_id")
@click.option("--limit", "-n", default=50, help="Maximum messages to show")
def view_session(session_id: str, limit: int):
    """View messages from a session."""
    session = parse_session(session_id)

    if not session:
        click.echo(click.style(f"Session {session_id} not found", fg="red"))
        raise SystemExit(1)

    click.echo()
    click.echo(click.style(f"Session: {session.session_id}", bold=True))
    click.echo(click.style(f"Project: {session.project}", fg="bright_black"))
    click.echo("-" * 80)

    messages = session.messages[:limit]

    for msg in messages:
        click.echo()

        if msg.role == "user":
            click.echo(click.style("User:", fg="green", bold=True))
        else:
            model = f" ({msg.model})" if msg.model else ""
            click.echo(click.style(f"Assistant{model}:", fg="blue", bold=True))

        # Show content
        content = msg.content[:500]
        if len(msg.content) > 500:
            content += "..."
        click.echo(content)

        # Show tool calls if any
        if msg.tool_calls:
            tools = ", ".join(tc.tool_name for tc in msg.tool_calls)
            click.echo(click.style(f"  [Tools: {tools}]", fg="yellow"))

    click.echo()
    click.echo(f"Showing {len(messages)} of {session.message_count} messages")


if __name__ == "__main__":
    main()
