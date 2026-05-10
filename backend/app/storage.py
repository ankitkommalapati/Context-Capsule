from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, Union
from uuid import uuid4
import json
import shutil
import re

from .config import DATA_DIR
from .models import Artifact, Capsule, CapsuleCreate, CapsuleUpdate, ContextCapture, RawContextItem


CAPSULES_DIR = DATA_DIR / "capsules"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def ensure_storage() -> None:
    CAPSULES_DIR.mkdir(parents=True, exist_ok=True)


def capsule_dir(capsule_id: str) -> Path:
    return CAPSULES_DIR / capsule_id


def capsule_path(capsule_id: str) -> Path:
    return capsule_dir(capsule_id) / "capsule.json"


def versions_dir(capsule_id: str) -> Path:
    return capsule_dir(capsule_id) / "versions"


def uploads_dir(capsule_id: str) -> Path:
    return capsule_dir(capsule_id) / "uploads"


def safe_filename(filename: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", filename).strip(".-")
    return cleaned or "artifact"


def artifact_path(destination: Path) -> str:
    try:
        return str(destination.relative_to(DATA_DIR.parent))
    except ValueError:
        return str(destination)


def list_capsules() -> list[Capsule]:
    ensure_storage()
    capsules: list[Capsule] = []
    for path in sorted(CAPSULES_DIR.glob("*/capsule.json")):
        capsules.append(Capsule.model_validate_json(path.read_text()))
    return capsules


def get_capsule(capsule_id: str) -> Capsule:
    path = capsule_path(capsule_id)
    if not path.exists():
        raise FileNotFoundError(capsule_id)
    return Capsule.model_validate_json(path.read_text())


def save_capsule(capsule: Capsule, create_version: bool = True) -> Capsule:
    ensure_storage()
    capsule.updated_at = now_iso()
    directory = capsule_dir(capsule.id)
    directory.mkdir(parents=True, exist_ok=True)

    if create_version:
        capsule.latest_version += 1
        snapshot_dir = versions_dir(capsule.id)
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        snapshot_path = snapshot_dir / f"v{capsule.latest_version}.json"
        snapshot_path.write_text(capsule.model_dump_json(indent=2))

    capsule_path(capsule.id).write_text(capsule.model_dump_json(indent=2))
    return capsule


def create_capsule(payload: CapsuleCreate) -> Capsule:
    created_at = now_iso()
    capsule = Capsule(
        id=str(uuid4()),
        name=payload.name,
        user_goal=payload.user_goal,
        created_at=created_at,
        updated_at=created_at,
    )
    return save_capsule(capsule)


def update_capsule(capsule_id: str, payload: CapsuleUpdate) -> Capsule:
    capsule = get_capsule(capsule_id)
    update = payload.model_dump(exclude_unset=True)
    for key, value in update.items():
        setattr(capsule, key, value)
    return save_capsule(capsule)


def add_context_item(payload: ContextCapture) -> Capsule:
    capsule = get_capsule(payload.capsule_id)
    capsule.raw_context_items.append(
        RawContextItem(
            id=str(uuid4()),
            source=payload.source,
            title=payload.title,
            url=payload.url,
            content=payload.content,
            created_at=now_iso(),
        )
    )
    return save_capsule(capsule)


def add_uploaded_file(capsule_id: str, source_path: Path, filename: str, content_type: Optional[str]) -> Capsule:
    capsule = get_capsule(capsule_id)
    destination_dir = uploads_dir(capsule_id)
    destination_dir.mkdir(parents=True, exist_ok=True)
    file_id = str(uuid4())
    destination = destination_dir / f"{file_id}-{safe_filename(filename)}"
    shutil.copyfile(source_path, destination)

    summary = None
    if content_type and (content_type.startswith("text/") or content_type in {"application/json"}):
        try:
            summary = destination.read_text(errors="replace")[:12000]
        except OSError:
            summary = None

    capsule.artifacts.append(
        Artifact(
            id=file_id,
            name=filename,
            kind=content_type or "application/octet-stream",
            path=artifact_path(destination),
            summary=summary,
            created_at=now_iso(),
        )
    )
    return save_capsule(capsule)


def add_text_artifact(capsule_id: str, filename: str, content: str, kind: str, summary: Optional[str] = None) -> Capsule:
    capsule = get_capsule(capsule_id)
    destination_dir = uploads_dir(capsule_id)
    destination_dir.mkdir(parents=True, exist_ok=True)
    file_id = str(uuid4())
    destination = destination_dir / f"{file_id}-{safe_filename(filename)}"
    destination.write_text(content)
    capsule.artifacts.append(
        Artifact(
            id=file_id,
            name=filename,
            kind=kind,
            path=artifact_path(destination),
            summary=summary if summary is not None else content[:12000],
            created_at=now_iso(),
        )
    )
    return save_capsule(capsule)


def list_versions(capsule_id: str) -> list[dict[str, Union[int, str]]]:
    directory = versions_dir(capsule_id)
    if not directory.exists():
        return []
    versions = []
    for path in sorted(directory.glob("v*.json")):
        try:
            version = int(path.stem.removeprefix("v"))
        except ValueError:
            continue
        versions.append({"version": version, "path": str(path)})
    return versions


def capsule_to_json(capsule: Capsule) -> dict:
    return json.loads(capsule.model_dump_json())
