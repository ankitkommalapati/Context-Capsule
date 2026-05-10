from __future__ import annotations

from pydantic import BaseModel, Field
from typing import Any, Optional


class Artifact(BaseModel):
    id: str
    name: str
    kind: str
    path: Optional[str] = None
    summary: Optional[str] = None
    created_at: str


class RawContextItem(BaseModel):
    id: str
    source: str
    title: Optional[str] = None
    url: Optional[str] = None
    content: str
    created_at: str


class Capsule(BaseModel):
    id: str
    name: str
    user_goal: str = ""
    current_state: str = ""
    important_decisions: list[str] = Field(default_factory=list)
    open_tasks: list[str] = Field(default_factory=list)
    known_problems: list[str] = Field(default_factory=list)
    style_preferences: list[str] = Field(default_factory=list)
    artifacts: list[Artifact] = Field(default_factory=list)
    raw_context_items: list[RawContextItem] = Field(default_factory=list)
    created_at: str
    updated_at: str
    latest_version: int = 0


class CapsuleCreate(BaseModel):
    name: str
    user_goal: str = ""


class CapsuleUpdate(BaseModel):
    name: Optional[str] = None
    user_goal: Optional[str] = None
    current_state: Optional[str] = None
    important_decisions: Optional[list[str]] = None
    open_tasks: Optional[list[str]] = None
    known_problems: Optional[list[str]] = None
    style_preferences: Optional[list[str]] = None


class ContextCapture(BaseModel):
    capsule_id: str
    source: str
    content: str
    title: Optional[str] = None
    url: Optional[str] = None


class SummarizeRequest(BaseModel):
    include_raw_context: bool = True


class HandoffResponse(BaseModel):
    markdown: str
    capsule: dict[str, Any]
