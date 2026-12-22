import json
from pathlib import Path

import pytest

from news_digest.config import Settings, load_profile, load_sources
from news_digest.history import load_history

ROOT = Path(__file__).resolve().parents[1]


def test_missing_settings_use_safe_defaults():
    settings = Settings.from_environment({})

    assert settings.language == "English"
    assert settings.is_manual_run is False
    assert settings.telegram_token == ""
    assert settings.gemini_api_key == ""


def test_language_and_manual_runs_come_from_the_environment():
    settings = Settings.from_environment(
        {"DIGEST_LANG": "Croatian", "GITHUB_EVENT_NAME": "workflow_dispatch"}
    )

    assert settings.language == "Croatian"
    assert settings.is_manual_run is True


def test_scheduled_runs_are_not_treated_as_manual():
    settings = Settings.from_environment({"GITHUB_EVENT_NAME": "schedule"})

    assert settings.is_manual_run is False


def test_empty_source_list_is_rejected(tmp_path):
    path = tmp_path / "sources.toml"
    path.write_text("source = []\n")

    with pytest.raises(ValueError, match="lists no sources"):
        load_sources(path)


def test_unknown_source_kind_is_rejected(tmp_path):
    path = tmp_path / "sources.toml"
    path.write_text(
        '[[source]]\nname = "Example"\nurl = "https://example.com/feed"\nkind = "blog"\n'
    )

    with pytest.raises(ValueError, match="kind must be one of"):
        load_sources(path)


def test_missing_profile_is_empty(tmp_path):
    assert load_profile(tmp_path / "missing.md") == ""


def test_committed_project_files_load():
    sources = load_sources(ROOT / "sources.toml")
    profile = load_profile(ROOT / "profile.md")
    history = load_history(ROOT / "sent.json")
    stored = json.loads((ROOT / "sent.json").read_text())

    assert sources
    assert {source.is_first_party for source in sources} <= {True, False}
    assert "AI coding tools" in profile
    assert history.last_sent_at is not None
    assert stored["links"]
