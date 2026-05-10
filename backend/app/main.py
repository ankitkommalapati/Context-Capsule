from __future__ import annotations

from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Union
from zipfile import ZipFile, ZIP_DEFLATED
import json

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, Response

from .config import ROOT_DIR
from .groq_client import summarize_import_with_groq, summarize_with_groq
from .handoff import build_handoff_markdown
from .importers import parse_claude_export
from .models import CapsuleCreate, CapsuleUpdate, ContextCapture, HandoffResponse, SummarizeRequest
from .storage import (
    add_context_item,
    add_text_artifact,
    add_uploaded_file,
    capsule_to_json,
    create_capsule,
    get_capsule,
    list_capsules,
    list_versions,
    save_capsule,
    update_capsule,
)


app = FastAPI(title="Context Capsule", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def apply_summary_to_capsule(capsule_id: str, summary: dict) -> dict:
    capsule = get_capsule(capsule_id)
    capsule.user_goal = summary.get("user_goal", capsule.user_goal) or ""
    capsule.current_state = summary.get("current_state", capsule.current_state) or ""
    capsule.important_decisions = summary.get("important_decisions", capsule.important_decisions) or []
    capsule.open_tasks = summary.get("open_tasks", capsule.open_tasks) or []
    capsule.known_problems = summary.get("known_problems", capsule.known_problems) or []
    capsule.style_preferences = summary.get("style_preferences", capsule.style_preferences) or []
    return capsule_to_json(save_capsule(capsule))


@app.get("/")
def root() -> dict[str, str]:
    return {"name": "Context Capsule", "status": "running"}


@app.get("/capsules")
def capsules() -> list[dict]:
    return [capsule_to_json(capsule) for capsule in list_capsules()]


@app.post("/capsules")
def create(payload: CapsuleCreate) -> dict:
    return capsule_to_json(create_capsule(payload))


@app.get("/capsules/{capsule_id}")
def read(capsule_id: str) -> dict:
    try:
        return capsule_to_json(get_capsule(capsule_id))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Capsule not found")


@app.patch("/capsules/{capsule_id}")
def update(capsule_id: str, payload: CapsuleUpdate) -> dict:
    try:
        return capsule_to_json(update_capsule(capsule_id, payload))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Capsule not found")


@app.post("/context")
def capture_context(payload: ContextCapture) -> dict:
    try:
        return capsule_to_json(add_context_item(payload))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Capsule not found")


@app.post("/capsules/{capsule_id}/files")
async def upload_file(capsule_id: str, file: UploadFile = File(...)) -> dict:
    try:
        get_capsule(capsule_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Capsule not found")

    with NamedTemporaryFile(delete=False, suffix=Path(file.filename or "").suffix) as tmp:
        tmp_path = Path(tmp.name)
        tmp.write(await file.read())

    try:
        capsule = add_uploaded_file(capsule_id, tmp_path, file.filename or "upload", file.content_type)
        return capsule_to_json(capsule)
    finally:
        tmp_path.unlink(missing_ok=True)


@app.post("/capsules/{capsule_id}/imports/claude")
async def import_claude_export(capsule_id: str, file: UploadFile = File(...)) -> dict:
    try:
        capsule = get_capsule(capsule_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Capsule not found")

    with NamedTemporaryFile(delete=False, suffix=Path(file.filename or "").suffix) as tmp:
        tmp_path = Path(tmp.name)
        tmp.write(await file.read())

    try:
        parsed = parse_claude_export(tmp_path)
        add_uploaded_file(capsule_id, tmp_path, file.filename or "claude-export", file.content_type)
        add_text_artifact(
            capsule_id,
            f"{Path(file.filename or 'claude-export').stem}-normalized.md",
            parsed.markdown,
            "text/markdown",
            parsed.context_note,
        )
        add_context_item(
            ContextCapture(
                capsule_id=capsule_id,
                source="claude-import",
                title=parsed.title,
                content=parsed.context_note,
            )
        )
        summary = await summarize_import_with_groq(capsule, parsed.title, parsed.markdown)
        capsule_json = apply_summary_to_capsule(capsule_id, summary)
        return {
            "capsule": capsule_json,
            "import": {
                "title": parsed.title,
                "conversations_count": parsed.conversations_count,
                "projects_count": parsed.projects_count,
                "memories_count": parsed.memories_count,
            },
        }
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Claude import failed: {exc}")
    finally:
        tmp_path.unlink(missing_ok=True)


@app.post("/capsules/{capsule_id}/summarize")
async def summarize(capsule_id: str, payload: SummarizeRequest) -> dict:
    try:
        capsule = get_capsule(capsule_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Capsule not found")

    try:
        summary = await summarize_with_groq(capsule, payload.include_raw_context)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Groq summarization failed: {exc}")

    return apply_summary_to_capsule(capsule_id, summary)


@app.get("/capsules/{capsule_id}/handoff", response_model=HandoffResponse)
def handoff(capsule_id: str) -> HandoffResponse:
    try:
        capsule = get_capsule(capsule_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Capsule not found")
    return HandoffResponse(markdown=build_handoff_markdown(capsule), capsule=capsule_to_json(capsule))


@app.get("/capsules/{capsule_id}/export.md")
def export_markdown(capsule_id: str) -> PlainTextResponse:
    try:
        capsule = get_capsule(capsule_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Capsule not found")
    return PlainTextResponse(build_handoff_markdown(capsule), media_type="text/markdown")


@app.get("/capsules/{capsule_id}/export.json")
def export_json(capsule_id: str) -> JSONResponse:
    try:
        capsule = get_capsule(capsule_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Capsule not found")
    return JSONResponse(capsule_to_json(capsule))


@app.get("/capsules/{capsule_id}/export.zip")
def export_zip(capsule_id: str) -> Response:
    try:
        capsule = get_capsule(capsule_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Capsule not found")

    markdown = build_handoff_markdown(capsule)
    capsule_json = json.dumps(capsule_to_json(capsule), indent=2)
    with NamedTemporaryFile(suffix=".zip", delete=False) as tmp:
        zip_path = Path(tmp.name)

    try:
        with ZipFile(zip_path, "w", ZIP_DEFLATED) as archive:
            archive.writestr("handoff.md", markdown)
            archive.writestr("context.json", capsule_json)
            for artifact in capsule.artifacts:
                if artifact.path:
                    artifact_path = Path(artifact.path)
                    if not artifact_path.is_absolute():
                        artifact_path = ROOT_DIR / artifact_path
                    if artifact_path.exists():
                        archive.write(artifact_path, f"files/{artifact_path.name}")
        data = zip_path.read_bytes()
    finally:
        zip_path.unlink(missing_ok=True)

    return Response(
        data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{capsule.name}-context-capsule.zip"'},
    )


@app.get("/capsules/{capsule_id}/versions")
def versions(capsule_id: str) -> list[dict[str, Union[int, str]]]:
    try:
        get_capsule(capsule_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Capsule not found")
    return list_versions(capsule_id)
