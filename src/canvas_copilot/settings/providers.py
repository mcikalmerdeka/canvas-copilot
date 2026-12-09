"""Evolink provider — the single backend Canvas Copilot talks to.

Evolink exposes an OpenAI-compatible Responses API at `direct.evolink.ai`, so
Prompt Generation calls ride the OpenAI SDK client pointed at that base URL.
Image Generation runs on Evolink's async task API instead, which lives in
`core/evolink_api.py`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from openai import OpenAI

PROVIDER_LABEL = "Evolink"
API_KEY_ENV_VAR = "EVOLINK_API_KEY"
RESPONSES_BASE_URL = "https://direct.evolink.ai/v1"


@dataclass(frozen=True)
class ProviderContext:
    """Everything the modes need to talk to Evolink."""

    api_key: str
    client: OpenAI


def get_api_key() -> str | None:
    """Read the Evolink API key from the environment."""
    return os.getenv(API_KEY_ENV_VAR) or None


def missing_key_message() -> str:
    """Error text shown when EVOLINK_API_KEY is not configured."""
    return f"Missing {API_KEY_ENV_VAR} — add it to your .env file and restart the app."


def build_context(api_key: str) -> ProviderContext:
    """Build the provider context with an OpenAI SDK client for text calls."""
    client = OpenAI(api_key=api_key, base_url=RESPONSES_BASE_URL)
    return ProviderContext(api_key=api_key, client=client)
