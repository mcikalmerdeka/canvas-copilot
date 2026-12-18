"""Tests for the Evolink provider (key lookup, text client construction)."""

from __future__ import annotations

from streamlit.errors import StreamlitSecretNotFoundError

import canvas_copilot.settings.providers as pr


class TestProviderConfiguration:
    def test_the_app_talks_to_evolink_only(self) -> None:
        assert pr.PROVIDER_LABEL == "Evolink"
        assert pr.API_KEY_ENV_VAR == "EVOLINK_API_KEY"

    def test_text_calls_go_to_the_direct_gateway(self) -> None:
        assert pr.RESPONSES_BASE_URL == "https://direct.evolink.ai/v1"


class _MissingSecrets:
    """Stand-in for st.secrets when no local secrets.toml exists."""

    def get(self, name: str):
        raise StreamlitSecretNotFoundError("No secrets found.")


class TestApiKeyLookup:
    def test_returns_the_evolink_key(self, monkeypatch) -> None:
        monkeypatch.setattr(pr.st, "secrets", {})
        monkeypatch.setenv("EVOLINK_API_KEY", "ek-evolink-test")
        assert pr.get_api_key() == "ek-evolink-test"

    def test_streamlit_secret_takes_precedence_over_env(self, monkeypatch) -> None:
        monkeypatch.setattr(pr.st, "secrets", {"EVOLINK_API_KEY": "ek-from-secrets"})
        monkeypatch.setenv("EVOLINK_API_KEY", "ek-from-env")
        assert pr.get_api_key() == "ek-from-secrets"

    def test_missing_secrets_file_falls_back_to_env(self, monkeypatch) -> None:
        monkeypatch.setattr(pr.st, "secrets", _MissingSecrets())
        monkeypatch.setenv("EVOLINK_API_KEY", "ek-from-env")
        assert pr.get_api_key() == "ek-from-env"

    def test_secret_value_is_trimmed(self, monkeypatch) -> None:
        monkeypatch.setattr(pr.st, "secrets", {"EVOLINK_API_KEY": "  ek-secret  "})
        assert pr.get_api_key() == "ek-secret"

    def test_missing_key_returns_none(self, monkeypatch) -> None:
        monkeypatch.setattr(pr.st, "secrets", {})
        monkeypatch.delenv("EVOLINK_API_KEY", raising=False)
        assert pr.get_api_key() is None


class TestMissingKeyMessage:
    def test_message_names_the_env_var_to_add(self) -> None:
        message = pr.missing_key_message()
        assert "EVOLINK_API_KEY" in message
        assert "sidebar" not in message.lower()


class TestBuildContext:
    def test_context_points_the_openai_sdk_at_the_gateway(self) -> None:
        ctx = pr.build_context("ek-test")
        assert str(ctx.client.base_url) == "https://direct.evolink.ai/v1/"
        assert ctx.client.api_key == "ek-test"
        assert ctx.api_key == "ek-test"
