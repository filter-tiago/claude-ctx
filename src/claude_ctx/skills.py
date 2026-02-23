"""Skill file management for creating skills from session analysis."""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional


@dataclass
class SkillResult:
    """Result of a skill creation attempt."""

    created: bool
    path: str
    merged: bool = False
    error: Optional[str] = None
    conflict: bool = False
    existing_content: Optional[str] = None


def get_skill_path(
    skill_name: str,
    scope: Literal["project", "global"],
    project_path: Optional[str] = None,
) -> Path:
    """
    Get the path where a skill file should be created.

    Args:
        skill_name: Name of the skill (will become directory name)
        scope: "project" or "global"
        project_path: Required if scope is "project"

    Returns:
        Path to the SKILL.md file
    """
    if scope == "global":
        base_dir = Path.home() / ".claude" / "skills"
    else:
        if not project_path:
            raise ValueError("project_path required for project-scoped skills")
        base_dir = Path(project_path) / ".claude" / "skills"

    return base_dir / skill_name / "SKILL.md"


def check_skill_exists(
    skill_name: str,
    scope: Literal["project", "global"],
    project_path: Optional[str] = None,
) -> tuple[bool, Optional[str]]:
    """
    Check if a skill already exists at the target path.

    Returns:
        Tuple of (exists, existing_content if exists)
    """
    skill_path = get_skill_path(skill_name, scope, project_path)

    if skill_path.exists():
        try:
            existing_content = skill_path.read_text()
            return (True, existing_content)
        except (IOError, PermissionError):
            return (True, None)

    return (False, None)


def create_skill(
    skill_name: str,
    content: str,
    scope: Literal["project", "global"],
    project_path: Optional[str] = None,
    overwrite: bool = False,
) -> SkillResult:
    """
    Create a skill file.

    Args:
        skill_name: Name of the skill (will become directory name)
        content: Full SKILL.md content
        scope: "project" or "global"
        project_path: Required if scope is "project"
        overwrite: If True, overwrite existing skill

    Returns:
        SkillResult with creation status
    """
    # Validate inputs
    if not skill_name or not skill_name.strip():
        return SkillResult(
            created=False,
            path="",
            error="Skill name cannot be empty",
        )

    if not content or not content.strip():
        return SkillResult(
            created=False,
            path="",
            error="Skill content cannot be empty",
        )

    if scope == "project" and not project_path:
        return SkillResult(
            created=False,
            path="",
            error="Project path required for project-scoped skills",
        )

    # Sanitize skill name (allow alphanumeric, hyphens, underscores)
    sanitized_name = "".join(
        c for c in skill_name.strip()
        if c.isalnum() or c in "-_"
    )
    if not sanitized_name:
        return SkillResult(
            created=False,
            path="",
            error="Invalid skill name (must contain alphanumeric characters)",
        )

    try:
        skill_path = get_skill_path(sanitized_name, scope, project_path)

        # Check for existing skill
        exists, existing_content = check_skill_exists(sanitized_name, scope, project_path)

        if exists and not overwrite:
            return SkillResult(
                created=False,
                path=str(skill_path),
                conflict=True,
                existing_content=existing_content,
            )

        # Create parent directories
        skill_path.parent.mkdir(parents=True, exist_ok=True)

        # Write skill file
        skill_path.write_text(content)

        return SkillResult(
            created=True,
            path=str(skill_path),
            merged=exists and overwrite,
        )

    except PermissionError:
        return SkillResult(
            created=False,
            path=str(skill_path) if 'skill_path' in locals() else "",
            error=f"Permission denied: cannot write to {skill_path}",
        )
    except OSError as e:
        return SkillResult(
            created=False,
            path=str(skill_path) if 'skill_path' in locals() else "",
            error=f"File system error: {str(e)}",
        )


def extract_skill_name_from_content(content: str) -> Optional[str]:
    """
    Extract skill name from SKILL.md content.

    Looks for YAML frontmatter with 'name' field, or falls back to
    first heading.

    Args:
        content: Full SKILL.md content

    Returns:
        Extracted name or None
    """
    import re

    # Try YAML frontmatter first
    frontmatter_match = re.match(r"^---\s*\n(.*?)\n---", content, re.DOTALL)
    if frontmatter_match:
        frontmatter = frontmatter_match.group(1)
        name_match = re.search(r"^name:\s*(.+)$", frontmatter, re.MULTILINE)
        if name_match:
            return name_match.group(1).strip().strip('"\'')

    # Fall back to first heading
    heading_match = re.search(r"^#\s+(.+)$", content, re.MULTILINE)
    if heading_match:
        # Convert to kebab-case
        heading = heading_match.group(1).strip()
        name = re.sub(r"[^\w\s-]", "", heading)
        name = re.sub(r"[\s_]+", "-", name).lower()
        return name

    return None


def list_skills(
    scope: Literal["project", "global", "both"] = "both",
    project_path: Optional[str] = None,
) -> list[dict]:
    """
    List existing skills.

    Args:
        scope: Which skills to list
        project_path: Required if scope includes "project"

    Returns:
        List of skill info dicts with name, path, scope
    """
    skills = []

    def scan_skills_dir(base_dir: Path, skill_scope: str) -> list[dict]:
        result = []
        if base_dir.exists():
            for skill_dir in base_dir.iterdir():
                if skill_dir.is_dir():
                    skill_file = skill_dir / "SKILL.md"
                    if skill_file.exists():
                        result.append({
                            "name": skill_dir.name,
                            "path": str(skill_file),
                            "scope": skill_scope,
                        })
        return result

    # Scan global skills
    if scope in ("global", "both"):
        global_dir = Path.home() / ".claude" / "skills"
        skills.extend(scan_skills_dir(global_dir, "global"))

    # Scan project skills
    if scope in ("project", "both") and project_path:
        project_dir = Path(project_path) / ".claude" / "skills"
        skills.extend(scan_skills_dir(project_dir, "project"))

    return skills
