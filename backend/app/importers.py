from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
from zipfile import ZipFile, BadZipFile
import json


@dataclass
class ParsedImport:
    title: str
    markdown: str
    context_note: str
    conversations_count: int
    projects_count: int
    memories_count: int


def _json_loads(raw: str) -> Any:
    raw = raw.strip()
    if not raw:
        return None
    if "\n" in raw and not raw.startswith(("[", "{")):
        return [json.loads(line) for line in raw.splitlines() if line.strip()]
    return json.loads(raw)


def _read_export_files(path: Path) -> dict[str, str]:
    try:
        with ZipFile(path) as archive:
            files = {}
            for name in archive.namelist():
                lower = name.lower()
                if lower.endswith((".json", ".jsonl", ".md", ".txt")):
                    with archive.open(name) as source:
                        files[name] = source.read().decode("utf-8", errors="replace")
            return files
    except BadZipFile:
        return {path.name: path.read_text(errors="replace")}


def _coerce_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for key in ("conversations", "data", "items", "projects", "memories"):
            if isinstance(value.get(key), list):
                return value[key]
    return []


def _stringify_leaf(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float, bool)):
        return str(value)
    return json.dumps(value, ensure_ascii=False, indent=2)


def _extract_content(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = [_extract_content(item) for item in value]
        return "\n".join(part for part in parts if part.strip())
    if isinstance(value, dict):
        for key in ("text", "content", "value", "message", "name", "file_name", "filename"):
            if key in value and isinstance(value[key], str):
                return value[key]
        meaningful = []
        for key, inner in value.items():
            if key in {"uuid", "id", "created_at", "updated_at", "index"}:
                continue
            extracted = _extract_content(inner)
            if extracted.strip():
                meaningful.append(f"{key}: {extracted}")
        return "\n".join(meaningful)
    return _stringify_leaf(value)


def _message_role(message: dict[str, Any]) -> str:
    for key in ("sender", "role", "author", "type"):
        value = message.get(key)
        if isinstance(value, str) and value.strip():
            normalized = value.strip().lower()
            if normalized in {"human", "user"}:
                return "user"
            if normalized in {"assistant", "claude"}:
                return "assistant"
            return value.strip()
    return "message"


def _format_metadata(item: dict[str, Any], keys: list[str]) -> str:
    lines = []
    for key in keys:
        value = item.get(key)
        if value in (None, "", [], {}):
            continue
        lines.append(f"- {key}: {_stringify_leaf(value)}")
    return "\n".join(lines)


def _format_attachments(message: dict[str, Any]) -> str:
    attachments = []
    for key in ("attachments", "files", "file_attachments", "documents"):
        value = message.get(key)
        if isinstance(value, list):
            attachments.extend(value)
        elif isinstance(value, dict):
            attachments.append(value)
    if not attachments:
        return ""
    rendered = []
    for index, attachment in enumerate(attachments, start=1):
        rendered.append(f"Attachment {index}:\n{_stringify_leaf(attachment)}")
    return "\n\n".join(rendered)


def _format_message(message: dict[str, Any], index: int) -> str:
    role = _message_role(message)
    created = message.get("created_at") or message.get("timestamp") or message.get("created")
    metadata = _format_metadata(message, ["uuid", "id", "model", "updated_at"])
    content = ""
    for key in ("text", "content", "message", "parts"):
        if key in message:
            content = _extract_content(message[key])
            break
    if not content:
        content = _extract_content(message)
    attachments = _format_attachments(message)

    header = f"### Message {index}: {role}"
    if created:
        header += f" ({created})"
    sections = [header]
    if metadata:
        sections.append(metadata)
    if content.strip():
        sections.append(content.strip())
    if attachments:
        sections.append(f"#### Attachments\n{attachments}")
    return "\n\n".join(sections)


def _conversation_messages(conversation: dict[str, Any]) -> list[dict[str, Any]]:
    for key in ("chat_messages", "messages", "turns"):
        value = conversation.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    return []


def _format_conversation(conversation: dict[str, Any], index: int) -> str:
    name = conversation.get("name") or conversation.get("title") or f"Conversation {index}"
    metadata = _format_metadata(
        conversation,
        ["uuid", "id", "created_at", "updated_at", "project_uuid", "project_id", "model"],
    )
    messages = _conversation_messages(conversation)
    rendered_messages = [_format_message(message, idx) for idx, message in enumerate(messages, start=1)]
    sections = [f"## Conversation {index}: {name}"]
    if metadata:
        sections.append(metadata)
    if rendered_messages:
        sections.append("\n\n".join(rendered_messages))
    else:
        sections.append(_extract_content(conversation))
    return "\n\n".join(section for section in sections if section.strip())


def _format_project(project: dict[str, Any], index: int) -> str:
    name = project.get("name") or project.get("title") or f"Project {index}"
    metadata = _format_metadata(project, ["uuid", "id", "created_at", "updated_at", "description"])
    prompt = project.get("prompt_template") or project.get("instructions") or project.get("custom_instructions")
    docs = project.get("docs") or project.get("documents") or project.get("files")
    sections = [f"## Project {index}: {name}"]
    if metadata:
        sections.append(metadata)
    if prompt:
        sections.append(f"### Project Instructions\n{_extract_content(prompt)}")
    if docs:
        sections.append(f"### Project Docs / Files\n{_extract_content(docs)}")
    return "\n\n".join(section for section in sections if section.strip())


def _format_memories(value: Any) -> str:
    if value in (None, "", [], {}):
        return ""
    if isinstance(value, list):
        return "\n\n".join(_extract_content(item) for item in value)
    if isinstance(value, dict):
        sections = []
        for key, inner in value.items():
            sections.append(f"## Memory: {key}\n\n{_extract_content(inner)}")
        return "\n\n".join(sections)
    return _extract_content(value)


def _find_named_json(parsed_files: dict[str, Any], suffix: str) -> Any:
    for name, value in parsed_files.items():
        if name.lower().endswith(suffix):
            return value
    return None


def parse_claude_export(path: Path) -> ParsedImport:
    raw_files = _read_export_files(path)
    parsed_files: dict[str, Any] = {}
    text_files: dict[str, str] = {}

    for name, raw in raw_files.items():
        lower = name.lower()
        if lower.endswith((".json", ".jsonl")):
            try:
                parsed_files[name] = _json_loads(raw)
            except json.JSONDecodeError:
                text_files[name] = raw
        else:
            text_files[name] = raw

    conversations_data = _find_named_json(parsed_files, "conversations.json")
    if conversations_data is None:
        conversations_data = _find_named_json(parsed_files, "conversations.jsonl")
    projects_data = _find_named_json(parsed_files, "projects.json")
    memories_data = _find_named_json(parsed_files, "memories.json")

    if conversations_data is None:
        for value in parsed_files.values():
            candidates = _coerce_list(value)
            if candidates and any(isinstance(item, dict) and _conversation_messages(item) for item in candidates):
                conversations_data = candidates
                break

    conversations = [item for item in _coerce_list(conversations_data) if isinstance(item, dict)]
    projects = [item for item in _coerce_list(projects_data) if isinstance(item, dict)]

    sections = ["# Claude Export Import", f"Source file: {path.name}"]
    if conversations:
        sections.append("# Conversations")
        sections.extend(_format_conversation(conversation, idx) for idx, conversation in enumerate(conversations, start=1))
    if projects:
        sections.append("# Projects")
        sections.extend(_format_project(project, idx) for idx, project in enumerate(projects, start=1))
    memories = _format_memories(memories_data)
    if memories:
        sections.append("# Memories")
        sections.append(memories)
    for name, raw in text_files.items():
        sections.append(f"# Additional File: {name}")
        sections.append(raw)

    if len(sections) <= 2:
        raise ValueError("No readable Claude conversations, projects, memories, or text files were found.")

    markdown = "\n\n".join(section for section in sections if section.strip())
    context_note = (
        f"Imported Claude export `{path.name}`. Preserved normalized transcript as a capsule artifact. "
        f"Parsed {len(conversations)} conversation(s), {len(projects)} project(s), "
        f"and {1 if memories else 0} memories section(s)."
    )
    return ParsedImport(
        title=f"Claude import: {path.name}",
        markdown=markdown,
        context_note=context_note,
        conversations_count=len(conversations),
        projects_count=len(projects),
        memories_count=1 if memories else 0,
    )
