from __future__ import annotations

from .models import Capsule


def bullet_list(items: list[str]) -> str:
    if not items:
        return "- None recorded"
    return "\n".join(f"- {item}" for item in items)


def raw_context_section(capsule: Capsule) -> str:
    if not capsule.raw_context_items:
        return "No raw context captured."
    sections = []
    for item in capsule.raw_context_items[-10:]:
        title = item.title or item.source
        url = f"\nURL: {item.url}" if item.url else ""
        content = item.content.strip()
        if len(content) > 5000:
            content = content[:5000] + "\n[Truncated]"
        sections.append(f"### {title}{url}\n\n{content}")
    return "\n\n".join(sections)


def build_handoff_markdown(capsule: Capsule) -> str:
    artifacts = [
        f"- {artifact.name} ({artifact.kind})"
        + (f": {artifact.summary[:300].strip()}" if artifact.summary else "")
        for artifact in capsule.artifacts
    ]
    artifact_text = "\n".join(artifacts) if artifacts else "- None recorded"

    return f"""# Context Capsule: {capsule.name}

## Resume Instruction
You are taking over from another LLM session. Use this context as the source of truth, preserve the user's intent, and continue from the open tasks without asking them to repeat prior context unless something is genuinely missing.

## User Goal
{capsule.user_goal or "Not recorded"}

## Current State
{capsule.current_state or "Not recorded"}

## Important Decisions
{bullet_list(capsule.important_decisions)}

## Open Tasks
{bullet_list(capsule.open_tasks)}

## Known Problems
{bullet_list(capsule.known_problems)}

## Style / Preferences
{bullet_list(capsule.style_preferences)}

## Files / Artifacts
{artifact_text}

## Recent Raw Context
{raw_context_section(capsule)}
"""
