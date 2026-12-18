"""Personal access gate for the single-user Canvas Copilot deployment.

Streamlit Community Cloud apps are public unless restricted in the workspace
sharing settings. Every action in this app spends the owner's Evolink credits,
so the app renders nothing until the owner enters the password stored in
Streamlit secrets (``APP_PASSWORD``). There is intentionally no rate limiting:
there is only one legitimate user.
"""

from __future__ import annotations

import hmac
import os

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

APP_PASSWORD_SECRET = "APP_PASSWORD"
AUTH_STATE_KEY = "authenticated"
PASSWORD_INPUT_KEY = "auth_password"
SUBMIT_KEY = "auth_submit"


def _read_app_password() -> str | None:
    """Return the configured password from st.secrets, then the environment."""
    try:
        secret = st.secrets.get(APP_PASSWORD_SECRET)
    except StreamlitSecretNotFoundError:
        secret = None
    value = secret if secret is not None else os.getenv(APP_PASSWORD_SECRET)
    if value is None:
        return None
    text = str(value)
    return text if text.strip() else None


def verify_password(candidate: str, expected: str) -> bool:
    """Compare passwords in constant time."""
    return hmac.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


def is_authenticated() -> bool:
    """Whether this browser session has already passed the password gate."""
    return st.session_state.get(AUTH_STATE_KEY) is True


def _render_login(expected: str) -> None:
    """Render the password form; on success rerun straight into the app."""
    _, center, _ = st.columns([1, 1.2, 1])
    with center:
        with st.container(border=True):
            st.subheader("Canvas Copilot")
            st.caption("Private workspace. Enter the app password to continue.")
            with st.form("auth_form", border=False):
                password = st.text_input(
                    "App password",
                    type="password",
                    key=PASSWORD_INPUT_KEY,
                    placeholder="App password",
                    label_visibility="collapsed",
                )
                submitted = st.form_submit_button(
                    "Unlock",
                    key=SUBMIT_KEY,
                    type="primary",
                    width="stretch",
                )
            if submitted:
                if verify_password(password, expected):
                    st.session_state[AUTH_STATE_KEY] = True
                    # Rerun so the unlock screen is replaced by the app rather
                    # than staying rendered above it in this same script run.
                    st.rerun()
                st.error("Incorrect password.")


def require_authentication() -> bool:
    """Gate the app: return True only for an authenticated owner session.

    Fails closed when ``APP_PASSWORD`` is missing so a forgotten secret can
    never leave the app open to anonymous visitors.
    """
    expected = _read_app_password()
    if expected is None:
        st.error(
            "Missing APP_PASSWORD — add it to your Streamlit app secrets "
            "(or local .env file) and restart the app."
        )
        return False
    if is_authenticated():
        return True
    _render_login(expected)
    return False
