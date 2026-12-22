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


def set_image_prompt(
    at,
    value: str,
    cursor: tuple[int, int] | None = None,
) -> None:
    """Set canonical Image Generation prompt state and optional saved caret."""
    at.session_state["image_gen_prompt"] = value
    if cursor is None:
        cursor = (len(value), len(value))
    at.session_state["ig_prompt_cursor"] = {"start": cursor[0], "end": cursor[1]}
    if "ig_pending_mentions" in at.session_state:
        at.session_state["ig_pending_mentions"] = []
    if "ig_pending_removals" in at.session_state:
        at.session_state["ig_pending_removals"] = []


def apply_pending_mentions(at) -> None:
    """Simulate the prompt editor's client-side pending edits in AppTest."""
    from canvas_copilot.modes import prompt_mentions as pm

    try:
        pending_removals = list(at.session_state["ig_pending_removals"])
    except KeyError:
        pending_removals = []
    if pending_removals:
        prompt = (
            at.session_state["image_gen_prompt"]
            if "image_gen_prompt" in at.session_state
            else ""
        )
        at.session_state["image_gen_prompt"] = pm.remove_mentions(
            prompt, pending_removals
        )
        at.session_state["ig_pending_removals"] = []

    try:
        pending = list(at.session_state["ig_pending_mentions"])
    except KeyError:
        pending = []
    if not pending:
        return
    prompt = (
        at.session_state["image_gen_prompt"]
        if "image_gen_prompt" in at.session_state
        else ""
    )
    try:
        cursor = at.session_state["ig_prompt_cursor"]
    except KeyError:
        cursor = None
    selection = None
    if isinstance(cursor, dict):
        selection = (cursor.get("start"), cursor.get("end"))
    for name in pending:
        prompt, caret = pm.insert_mention(prompt, name, selection)
        selection = (caret, caret)
    at.session_state["image_gen_prompt"] = prompt
    if selection is not None:
        at.session_state["ig_prompt_cursor"] = {"start": selection[0], "end": selection[1]}
    at.session_state["ig_pending_mentions"] = []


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
