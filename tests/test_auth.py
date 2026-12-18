"""Tests for the single-user password gate and Streamlit secrets lookup."""

from __future__ import annotations

from pathlib import Path

from streamlit.errors import StreamlitSecretNotFoundError
from streamlit.testing.v1 import AppTest

import canvas_copilot.auth as auth

ROOT_APP = Path(__file__).resolve().parents[1] / "streamlit_app.py"
TEST_PASSWORD = "correct-horse-battery-staple"
EMPTY_SECRETS = {"_testing_only": "no real secrets"}


class _MissingSecrets:
    """Stand-in for st.secrets when no local secrets.toml exists."""

    def get(self, name: str):
        raise StreamlitSecretNotFoundError("No secrets found.")


def _run_app(
    monkeypatch,
    *,
    secrets: dict | None = None,
    env_password: str | None = None,
    env_api_key: str | None = "ek-test-key",
) -> AppTest:
    """Start the real root entrypoint with a deterministic environment."""
    monkeypatch.setattr("dotenv.load_dotenv", lambda *args, **kwargs: None)
    if env_password is None:
        monkeypatch.delenv("APP_PASSWORD", raising=False)
    else:
        monkeypatch.setenv("APP_PASSWORD", env_password)
    if env_api_key is None:
        monkeypatch.delenv("EVOLINK_API_KEY", raising=False)
    else:
        monkeypatch.setenv("EVOLINK_API_KEY", env_api_key)

    at = AppTest.from_file(str(ROOT_APP))
    at.secrets = dict(secrets) if secrets else dict(EMPTY_SECRETS)
    at.run(timeout=20)
    return at


def _submit_password(at: AppTest, password: str) -> None:
    at.text_input(key="auth_password").input(password)
    at.button(key="auth_submit").click()
    at.run(timeout=20)


# ---------------------------------------------------------------------------
# Pure helpers
# ---------------------------------------------------------------------------

def test_verify_password_requires_an_exact_match() -> None:
    assert auth.verify_password("s3cret", "s3cret") is True
    assert auth.verify_password("wrong", "s3cret") is False
    assert auth.verify_password("", "s3cret") is False
    assert auth.verify_password("pässword", "pässword") is True


def test_password_prefers_streamlit_secrets(monkeypatch) -> None:
    monkeypatch.setattr(auth.st, "secrets", {"APP_PASSWORD": "from-secrets"})
    monkeypatch.setenv("APP_PASSWORD", "from-env")
    assert auth._read_app_password() == "from-secrets"


def test_password_falls_back_to_env_when_secrets_file_is_missing(monkeypatch) -> None:
    monkeypatch.setattr(auth.st, "secrets", _MissingSecrets())
    monkeypatch.setenv("APP_PASSWORD", "from-env")
    assert auth._read_app_password() == "from-env"


def test_blank_password_is_treated_as_missing(monkeypatch) -> None:
    monkeypatch.setattr(auth.st, "secrets", {"APP_PASSWORD": "   "})
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    assert auth._read_app_password() is None


# ---------------------------------------------------------------------------
# AppTest flows through the root entrypoint
# ---------------------------------------------------------------------------

def test_missing_app_password_fails_closed(monkeypatch) -> None:
    at = _run_app(monkeypatch, env_api_key="ek-should-not-matter")
    assert not at.exception
    assert any("APP_PASSWORD" in error.value for error in at.error)
    assert not at.text_input  # no password form to fill in
    assert not at.segmented_control  # none of the app UI is rendered


def test_wrong_password_keeps_the_app_locked(monkeypatch) -> None:
    at = _run_app(monkeypatch, secrets={"APP_PASSWORD": TEST_PASSWORD})
    assert not at.segmented_control

    _submit_password(at, "not-the-password")

    assert any("Incorrect password" in error.value for error in at.error)
    assert "authenticated" not in at.session_state
    assert not at.segmented_control


def test_correct_password_unlocks_the_app(monkeypatch) -> None:
    at = _run_app(
        monkeypatch,
        secrets={"APP_PASSWORD": TEST_PASSWORD, "EVOLINK_API_KEY": "ek-test-key"},
    )
    _submit_password(at, TEST_PASSWORD)

    assert not at.exception
    assert at.session_state["authenticated"] is True
    assert at.segmented_control(key="app_mode").value == "Image Generation"
    # The unlock screen is replaced, not left rendered above the app.
    assert not [field for field in at.text_input if field.key == "auth_password"]
    assert not [button for button in at.button if button.key == "auth_submit"]


def test_secret_password_wins_over_env_password(monkeypatch) -> None:
    at = _run_app(
        monkeypatch,
        secrets={"APP_PASSWORD": TEST_PASSWORD},
        env_password="env-password",
    )

    _submit_password(at, "env-password")
    assert "authenticated" not in at.session_state
    assert any("Incorrect password" in error.value for error in at.error)

    _submit_password(at, TEST_PASSWORD)
    assert at.session_state["authenticated"] is True
    assert at.segmented_control(key="app_mode").value == "Image Generation"


def test_env_password_still_works_locally(monkeypatch) -> None:
    at = _run_app(monkeypatch, env_password=TEST_PASSWORD)
    _submit_password(at, TEST_PASSWORD)

    assert not at.exception
    assert at.session_state["authenticated"] is True
    assert at.segmented_control(key="app_mode").value == "Image Generation"
