from __future__ import annotations

import json
import httpx
from typing import Any

from .config import get_settings
from .models import Capsule


GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"


SYSTEM_PROMPT = """You convert messy LLM chats, notes, extracted page text, and uploaded-file summaries into a portable context capsule.
Return valid JSON only. Do not wrap it in markdown.
Keep facts separate from guesses. If a field is not supported by the supplied context, leave it empty.
Schema:
{
  "user_goal": "string",
  "current_state": "string",
  "important_decisions": ["string"],
  "open_tasks": ["string"],
  "known_problems": ["string"],
  "style_preferences": ["string"]
}
"""

DETAILED_IMPORT_PROMPT = """You are creating a high-fidelity portable context capsule from a Claude export.
Return valid JSON only. Do not wrap it in markdown.

Critical requirements:
- Preserve every concrete detail that appears in the supplied text: goals, decisions, code/file references, bugs, errors, constraints, links, credentials placeholders, user preferences, project state, project instructions, memories, and attachment/file details.
- Do not collapse important specifics into vague summaries.
- If the text contains uploaded/attached-file metadata or content, describe it explicitly.
- Use chronology where it helps another LLM continue the work.
- If something is uncertain, label it as uncertain instead of inventing.

Schema:
{
  "user_goal": "string",
  "current_state": "detailed string, can be long",
  "important_decisions": ["specific string"],
  "open_tasks": ["specific string"],
  "known_problems": ["specific string"],
  "style_preferences": ["specific string"]
}
"""


def compact_capsule_input(capsule: Capsule, include_raw_context: bool) -> str:
    artifacts = "\n".join(
        f"- {artifact.name} ({artifact.kind}): {(artifact.summary or '')[:4000]}"
        for artifact in capsule.artifacts
    )
    raw_context = ""
    if include_raw_context:
        raw_context = "\n\n".join(
            f"Source: {item.source}\nTitle: {item.title or ''}\nURL: {item.url or ''}\nContent:\n{item.content[:8000]}"
            for item in capsule.raw_context_items[-20:]
        )

    return f"""Existing capsule:
Name: {capsule.name}
User goal: {capsule.user_goal}
Current state: {capsule.current_state}
Important decisions: {capsule.important_decisions}
Open tasks: {capsule.open_tasks}
Known problems: {capsule.known_problems}
Style preferences: {capsule.style_preferences}

Artifacts:
{artifacts or "None"}

Raw context:
{raw_context or "None"}
"""


def _chunk_text(text: str, max_chars: int = 22000) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + max_chars, len(text))
        boundary = text.rfind("\n## ", start, end)
        if boundary <= start + 4000:
            boundary = text.rfind("\n\n", start, end)
        if boundary <= start + 4000:
            boundary = end
        chunks.append(text[start:boundary].strip())
        start = boundary
    return [chunk for chunk in chunks if chunk]


async def _groq_json(system_prompt: str, user_prompt: str, timeout: int = 90) -> dict[str, Any]:
    settings = get_settings()
    if not settings.groq_api_key:
        raise RuntimeError("GROQ_API_KEY is missing. Add it to .env.")
    if not settings.groq_model:
        raise RuntimeError("GROQ_MODEL is missing. Add a Groq chat model name to .env.")

    payload = {
        "model": settings.groq_model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.1,
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": f"Bearer {settings.groq_api_key}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.post(GROQ_CHAT_COMPLETIONS_URL, headers=headers, json=payload)
        response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    return json.loads(content)


def _normalize_summary(value: dict[str, Any]) -> dict[str, Any]:
    return {
        "user_goal": str(value.get("user_goal") or ""),
        "current_state": str(value.get("current_state") or ""),
        "important_decisions": [str(item) for item in value.get("important_decisions") or []],
        "open_tasks": [str(item) for item in value.get("open_tasks") or []],
        "known_problems": [str(item) for item in value.get("known_problems") or []],
        "style_preferences": [str(item) for item in value.get("style_preferences") or []],
    }


async def summarize_with_groq(capsule: Capsule, include_raw_context: bool = True) -> dict:
    return _normalize_summary(await _groq_json(SYSTEM_PROMPT, compact_capsule_input(capsule, include_raw_context), 60))


async def summarize_import_with_groq(capsule: Capsule, import_title: str, import_markdown: str) -> dict:
    chunks = _chunk_text(import_markdown)
    chunk_summaries = []
    for index, chunk in enumerate(chunks, start=1):
        prompt = f"""Import title: {import_title}
Chunk {index} of {len(chunks)}

Existing capsule context:
Name: {capsule.name}
User goal: {capsule.user_goal}
Current state: {capsule.current_state}

Claude export text:
{chunk}
"""
        summary = _normalize_summary(await _groq_json(DETAILED_IMPORT_PROMPT, prompt, 120))
        chunk_summaries.append(summary)

    if len(chunk_summaries) == 1:
        return chunk_summaries[0]

    combined = json.dumps(chunk_summaries, ensure_ascii=False, indent=2)
    merge_prompt = f"""Merge these per-chunk Claude export summaries into one highly detailed context capsule.
Do not drop details just because they appear in only one chunk.
Deduplicate only when the same fact is clearly repeated.

Import title: {import_title}
Chunk summaries:
{combined}
"""
    return _normalize_summary(await _groq_json(DETAILED_IMPORT_PROMPT, merge_prompt, 120))
