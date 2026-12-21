"""Settings from the environment, plus the project files the user edits."""

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from news_digest.models import Source

TIMEZONE = ZoneInfo("Europe/Zagreb")
SOURCES_FILE = Path("sources.toml")
PROFILE_FILE = Path("profile.md")
HISTORY_FILE = Path("sent.json")

SOURCE_KINDS = {"first_party", "journalism"}


@dataclass(frozen=True, slots=True)
class Settings:
    gemini_api_key: str
    openrouter_api_key: str
    telegram_token: str
    telegram_chat_id: str
    language: str
    is_manual_run: bool

    @classmethod
    def from_environment(cls, environment: Mapping[str, str] = os.environ) -> "Settings":
        return cls(
            gemini_api_key=environment.get("GEMINI_API_KEY", ""),
            openrouter_api_key=environment.get("OPENROUTER_API_KEY", ""),
            telegram_token=environment.get("TG_TOKEN", ""),
            telegram_chat_id=environment.get("TG_CHAT_ID", ""),
            language=environment.get("DIGEST_LANG") or "English",
            is_manual_run=environment.get("GITHUB_EVENT_NAME") == "workflow_dispatch",
        )


def load_sources(path: Path = SOURCES_FILE) -> list[Source]:
    entries = tomllib.loads(path.read_text(encoding="utf-8")).get("source", [])
    if not entries:
        raise ValueError(f"{path} lists no sources")
    return [_to_source(entry) for entry in entries]


def load_profile(path: Path = PROFILE_FILE) -> str:
    return path.read_text(encoding="utf-8").strip() if path.exists() else ""


def _to_source(entry: dict) -> Source:
    if entry["kind"] not in SOURCE_KINDS:
        raise ValueError(f"{entry['name']}: kind must be one of {sorted(SOURCE_KINDS)}")
    return Source(
        name=entry["name"],
        url=entry["url"],
        is_first_party=entry["kind"] == "first_party",
        needs_ai_filter=entry.get("ai_filter", False),
    )
