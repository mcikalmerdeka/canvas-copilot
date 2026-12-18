"""Pytest fixtures shared across the Canvas Copilot test suite."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Make the project importable regardless of pytest invocation directory:
# the src/ tree (package source) and the tests/ directory (so sibling test
# modules can import each other) both land on sys.path.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = PROJECT_ROOT / "src"
for path in (SRC_DIR, PROJECT_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

TEST_APP_PASSWORD = "test-app-password"


def login_app(at) -> None:
    """Unlock the password gate on an AppTest app that has already run once."""
    at.text_input(key="auth_password").input(TEST_APP_PASSWORD)
    at.button(key="auth_submit").click()
    at.run(timeout=20)


@pytest.fixture(autouse=True)
def _isolate_local_env(monkeypatch):
    """Keep the developer's real .env out of the test process.

    The live integration module loads .env during collection when present;
    this fixture stops APP_PASSWORD and dotenv reloads from leaking into the
    bare-mode/AppTest flows (each test sets its own values explicitly).
    """
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    monkeypatch.delenv("APP_PASSWORD", raising=False)


@pytest.fixture()
def project_root() -> Path:
    """Absolute path to the repository root."""
    return PROJECT_ROOT


@pytest.fixture()
def package_root() -> Path:
    """Absolute path to the canvas_copilot package root (src/canvas_copilot)."""
    return PROJECT_ROOT / "src" / "canvas_copilot"
