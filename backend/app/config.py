from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from pydantic import BaseModel
from dotenv import load_dotenv
from typing import Optional
import os


ROOT_DIR = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT_DIR / "data"


class Settings(BaseModel):
    groq_api_key: Optional[str]
    groq_model: Optional[str]
    app_origin: str


@lru_cache
def get_settings() -> Settings:
    load_dotenv(ROOT_DIR / ".env")
    return Settings(
        groq_api_key=os.getenv("GROQ_API_KEY"),
        groq_model=os.getenv("GROQ_MODEL"),
        app_origin=os.getenv("APP_ORIGIN", "http://127.0.0.1:8000"),
    )
