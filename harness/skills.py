"""Lazy skill discovery, frontmatter parsing, and rendering."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Skill:
    """Metadata and lazy instructions for a discovered workspace skill."""

    name: str
    description: str
    instructions: str
    folder: str


def split_frontmatter(raw_text: str) -> tuple[dict[str, str], str]:
    """Split optional YAML-like --- frontmatter header from Markdown instructions."""
    text = raw_text.lstrip("\ufeff")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text

    closing_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            closing_idx = idx
            break

    if closing_idx is None:
        return {}, text

    header: dict[str, str] = {}
    for line in lines[1:closing_idx]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, value = stripped.split(":", 1)
        key = key.strip().lower()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            header[key] = value

    instructions = "\n".join(lines[closing_idx + 1 :]).lstrip("\r\n")
    return header, instructions


def discover_skills(workspace: Path) -> dict[str, Skill]:
    """Discover valid skills from <workspace>/skills/*/SKILL.md."""
    workspace_root = workspace.resolve()
    skills_dir = workspace_root / "skills"
    if not skills_dir.is_dir():
        return {}

    discovered: dict[str, Skill] = {}
    try:
        entries = sorted(skills_dir.iterdir(), key=lambda p: p.name)
    except OSError:
        return {}

    for entry in entries:
        if not entry.is_dir():
            continue
        skill_md = entry / "SKILL.md"
        if not skill_md.is_file():
            continue
        try:
            resolved_md = skill_md.resolve()
            if not resolved_md.is_relative_to(workspace_root):
                continue
            raw_text = resolved_md.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue

        header, instructions = split_frontmatter(raw_text)
        name = (header.get("name") or entry.name).strip()
        if not name:
            continue
        description = (header.get("description") or "").strip()
        folder = f"skills/{entry.name}"
        discovered[name] = Skill(
            name=name,
            description=description,
            instructions=instructions,
            folder=folder,
        )

    return discovered


def render_skill(skill: Skill, arguments: str = "") -> str:
    """Render a skill's folder path and instructions with argument substitution."""
    body = skill.instructions
    clean_args = arguments.strip()
    if "$ARGUMENTS" in body:
        body = body.replace("$ARGUMENTS", clean_args)
    elif clean_args:
        body = f"{body}\n\nARGUMENTS: {clean_args}"
    return f"Skill folder: {skill.folder}\n\n{body}"


def format_skills_for_system_prompt(skills: dict[str, Skill]) -> str:
    """Format skill names and descriptions (without full bodies) for the system prompt."""
    if not skills:
        return ""
    lines = [
        "Available skills (load instructions lazily with the use_skill tool when relevant):"
    ]
    for name in sorted(skills):
        skill = skills[name]
        desc = skill.description or "No description provided."
        lines.append(f"- {skill.name}: {desc}")
    return "\n".join(lines)
