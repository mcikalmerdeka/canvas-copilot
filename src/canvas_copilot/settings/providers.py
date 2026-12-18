"""Evolink provider — the single backend Canvas Copilot talks to.

Evolink exposes an OpenAI-compatible Responses API at `direct.evolink.ai`, so
Prompt Generation calls ride the OpenAI SDK client pointed at that base URL.
Image Generation runs on Evolink's async task API instead, which lives in
`core/evolink_api.py`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import streamlit as st
from openai import OpenAI
from streamlit.errors import StreamlitSecretNotFoundError

PROVIDER_LABEL = "Evolink"
API_KEY_ENV_VAR = "EVOLINK_API_KEY"
RESPONSES_BASE_URL = "https://direct.evolink.ai/v1"


@dataclass(frozen=True)
class ProviderContext:
    """Everything the modes need to talk to Evolink."""

    api_key: str
    client: OpenAI


def _read_secret(name: str) -> str | None:
    """Read a top-level secret, tolerating a missing local secrets.toml."""
    try:
        value = st.secrets.get(name)
    except StreamlitSecretNotFoundError:
        return None
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def get_api_key() -> str | None:
    """Read the Evolink key from Streamlit secrets, falling back to the environment.

    Streamlit Community Cloud stores the key in the app's Secrets settings
    (exposed through ``st.secrets``); local development keeps it in ``.env``.
    """
    return _read_secret(API_KEY_ENV_VAR) or os.getenv(API_KEY_ENV_VAR) or None


def missing_key_message() -> str:
    """Error text shown when EVOLINK_API_KEY is not configured."""
    return (
        f"Missing {API_KEY_ENV_VAR} — add it to your Streamlit app secrets "
        "(or local .env file) and restart the app."
    )


def build_context(api_key: str) -> ProviderContext:
    """Build the provider context with an OpenAI SDK client for text calls."""
    client = OpenAI(api_key=api_key, base_url=RESPONSES_BASE_URL)
    return ProviderContext(api_key=api_key, client=client)
