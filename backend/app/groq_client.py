from __future__ import annotations

import json
import httpx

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


async def summarize_with_groq(capsule: Capsule, include_raw_context: bool = True) -> dict:
    settings = get_settings()
    if not settings.groq_api_key:
        raise RuntimeError("GROQ_API_KEY is missing. Add it to .env.")
    if not settings.groq_model:
        raise RuntimeError("GROQ_MODEL is missing. Add a Groq chat model name to .env.")

    payload = {
        "model": settings.groq_model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": compact_capsule_input(capsule, include_raw_context)},
        ],
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": f"Bearer {settings.groq_api_key}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(GROQ_CHAT_COMPLETIONS_URL, headers=headers, json=payload)
        response.raise_for_status()
    content = response.json()["choices"][0]["message"]["content"]
    return json.loads(content)
