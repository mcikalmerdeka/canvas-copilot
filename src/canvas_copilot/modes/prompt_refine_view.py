"""Prompt refinement workspace UI.

The workspace owns presentation and session state only. Prompt construction and
the model call live in `prompt_refinement.py`; the underlying result remains in
the existing `pg_result` keys so the result card, download, and image handoff
keep working unchanged.
"""

from __future__ import annotations

import logging

import streamlit as st

from canvas_copilot import ui
from canvas_copilot.modes import prompt_catalog as catalog
from canvas_copilot.modes import prompt_generation as pg
from canvas_copilot.modes import prompt_refinement as prf
from canvas_copilot.modes.prompt_formats import PROMPT_FORMATS, get_format
from canvas_copilot.settings import providers as pr

logger = logging.getLogger(__name__)

# Refinement replaces the builder and the legacy forms, and Streamlit drops
# widget state for widgets that are not rendered. Snapshot these text/select
# keys on entry and restore them on exit so Back never returns to an empty form.
# File-uploader widgets cannot be restored through session state (Streamlit
# forbids it); the generated result keeps its source image in `pg_result_image`
# for refinement and handoff, while a new generation needs a fresh upload.
_FORM_STATE_KEYS: tuple[str, ...] = (
    "pb_base_prompt",
    "pb_subject",
    "pb_subject_type",
    "pb_preset",
    "pb_section",
    *(f"pb_{facet.id}" for facet in catalog.FACETS),
    "pg_raw_prompt",
    "pg_extra_direction",
    "pg_edit_request",
)


# ---------------------------------------------------------------------------
# State helpers
# ---------------------------------------------------------------------------

def _versions() -> list[dict]:
    return st.session_state.setdefault("pg_refine_versions", [])


def _current_prompt() -> str:
    versions = _versions()
    return versions[-1]["prompt"] if versions else ""


def _result_format() -> str:
    return st.session_state.get("pg_result_format", "format_1")


def _result_meta(result_format: str) -> dict[str, object]:
    if result_format == "edit":
        return pg.EDIT_RESULT_META
    if result_format in PROMPT_FORMATS:
        return get_format(result_format)
    return get_format("format_1")


def _code_language(meta: dict[str, object]) -> str:
    return "json" if meta["is_json"] else "text"


def _snapshot_form_state() -> None:
    """Save form widgets before the refine workspace unmounts them."""
    snapshot: dict[str, object] = {}
    for key in _FORM_STATE_KEYS:
        if key in st.session_state:
            value = st.session_state[key]
            snapshot[key] = list(value) if isinstance(value, list) else value
    st.session_state["pg_refine_form_state"] = snapshot


def restore_form_state() -> None:
    """Put the form widgets back after the refine workspace closes."""
    snapshot = st.session_state.pop("pg_refine_form_state", None)
    if not snapshot:
        return
    for key, value in snapshot.items():
        st.session_state[key] = list(value) if isinstance(value, list) else value


def start() -> None:
    """Open the workspace, or resume it when the versions already match."""
    prompt = st.session_state.get("pg_result")
    if not prompt:
        st.session_state["pg_refine_active"] = False
        return

    _snapshot_form_state()
    versions = st.session_state.get("pg_refine_versions") or []
    st.session_state["pg_refine_active"] = True
    st.session_state.pop("pg_refine_error", None)
    if versions and versions[-1].get("prompt") == prompt:
        return

    st.session_state["pg_refine_versions"] = [
        {"prompt": prompt, "request": "", "history": []}
    ]
    st.session_state["pg_refine_messages"] = []
    st.session_state.pop("pg_refine_image_url", None)


def _resolve_image_url(ctx: pr.ProviderContext) -> str | None:
    """Resolve the stored source image once per provider; Evolink uploads are cached."""
    image = st.session_state.get("pg_result_image")
    if not image:
        return None
    cached = st.session_state.get("pg_refine_image_url")
    if isinstance(cached, dict) and cached.get("provider") == ctx.provider_id:
        return cached.get("url")
    url = pg.resolve_image_ref(ctx, image["bytes"], image["mime"], image["name"])
    st.session_state["pg_refine_image_url"] = {
        "provider": ctx.provider_id,
        "url": url,
    }
    return url


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------

def _send(ctx: pr.ProviderContext, result_format: str, request: str) -> None:
    request = request.strip()
    if not request:
        return

    messages = st.session_state.setdefault("pg_refine_messages", [])
    versions = _versions()
    current_version = versions[-1] if versions else {"history": []}
    history = list(current_version.get("history", []))
    current = _current_prompt()
    messages.append({"role": "user", "content": request})
    st.session_state.pop("pg_refine_error", None)

    try:
        with st.spinner("Revising your prompt…"):
            image_url = _resolve_image_url(ctx) if st.session_state.get("pg_result_image") else None
            revised = prf.generate_refined_prompt(
                ctx.client,
                result_format,
                current,
                request,
                history=history,
                image_url=image_url,
            )
        if not revised.strip():
            raise RuntimeError("The model returned an empty revised prompt.")
    except Exception as exc:  # noqa: BLE001 — surface any API/validation failure in the UI
        logger.error("Prompt refinement failed (format=%s): %s", result_format, exc)
        st.session_state["pg_refine_error"] = str(exc)
        # A cached URL may be the reason the call failed; let the retry re-resolve it.
        st.session_state.pop("pg_refine_image_url", None)
        st.rerun()
        return

    version = len(versions) + 1
    versions.append(
        {
            "prompt": revised,
            "request": request,
            "history": [*history, request],
        }
    )
    messages.append({"role": "assistant", "content": revised, "version": version})
    st.session_state["pg_result"] = revised
    st.toast(f"Version {version} ready", icon=":material/check_circle:")
    st.rerun()


def _render_chat(
    ctx: pr.ProviderContext,
    result_format: str,
    meta: dict[str, object],
) -> None:
    messages = st.session_state.get("pg_refine_messages") or []
    if not messages:
        st.caption(
            "Describe what to change. Every message returns a complete revised prompt; "
            "version 1 is the prompt you generated."
        )

    for message in messages:
        with st.chat_message(message["role"]):
            if message["role"] == "assistant":
                version = message.get("version")
                if version:
                    st.caption(f"Version {version} applied")
                with st.expander("Show revised prompt"):
                    st.code(
                        message["content"],
                        language=_code_language(meta),
                        wrap_lines=True,
                    )
            else:
                st.markdown(message["content"])

    error = st.session_state.get("pg_refine_error")
    if error:
        st.error(f"Revision failed: {error}")

    request = st.chat_input("Describe what to change…", key="pg_refine_input")
    if request:
        _send(ctx, result_format, request)


# ---------------------------------------------------------------------------
# Current prompt, versions, actions
# ---------------------------------------------------------------------------

def _render_image() -> None:
    image = st.session_state.get("pg_result_image")
    if not image:
        return
    st.image(
        image["bytes"],
        caption=f"{image['name']} · attached as refinement context",
        width="stretch",
    )


def _restore(index: int) -> None:
    versions = _versions()
    if not 0 <= index < len(versions) - 1:
        return
    restored_version = versions[index]
    versions.append(
        {
            "prompt": restored_version["prompt"],
            "request": f"Restored version {index + 1}",
            "history": list(restored_version.get("history", [])),
        }
    )
    st.session_state["pg_result"] = restored_version["prompt"]
    st.toast(f"Version {index + 1} restored", icon=":material/history:")
    st.rerun()


def _render_versions() -> None:
    versions = _versions()
    with st.expander(f"Version history ({len(versions)})"):
        for index, version in enumerate(versions):
            label = version.get("request") or "Generated prompt"
            st.caption(f"Version {index + 1} · {label}")
            preview = version["prompt"]
            if len(preview) > 280:
                preview = preview[:280].rstrip() + "…"
            st.code(preview, language="text", wrap_lines=True)
            if index < len(versions) - 1 and st.button(
                f"Restore version {index + 1}",
                key=f"pg_refine_restore_{index}",
            ):
                _restore(index)


def _render_current_prompt(result_format: str, meta: dict[str, object]) -> None:
    current = _current_prompt()
    versions = _versions()

    with st.container(border=True):
        ui.section(
            "Current prompt",
            f"{meta['label']} · {max(len(versions), 1)} version(s)",
        )
        if meta["is_json"]:
            parsed = pg.try_parse_json(current)
            if parsed is not None:
                st.json(parsed)
            else:
                st.error(
                    "The current prompt is not valid JSON — showing the raw output instead."
                )
                st.code(current, language="text", wrap_lines=True)
        else:
            st.markdown(current)

        with st.expander("Raw prompt"):
            st.code(current, language=_code_language(meta), wrap_lines=True)

        _render_image()
        _render_versions()

    _render_actions(meta)


def _render_actions(meta: dict[str, object]) -> None:
    prompt = _current_prompt()
    download_column, handoff_column, back_column = st.columns(3)

    with download_column:
        st.download_button(
            "Download prompt",
            data=prompt,
            file_name=pg.result_filename(meta),
            mime="application/json" if meta["is_json"] else "text/markdown",
            icon=":material/download:",
            width="stretch",
        )
    with handoff_column:
        if st.button(
            "Use in Image Generation",
            icon=":material/arrow_forward:",
            width="stretch",
        ):
            st.session_state["pending_mode"] = "Image Generation"
            st.session_state["image_gen_prompt"] = prompt
            image = st.session_state.get("pg_result_image")
            if image:
                st.session_state["pending_handoff_image"] = image
            st.rerun()
    with back_column:
        if st.button(
            "Back to result",
            icon=":material/arrow_back:",
            width="stretch",
        ):
            st.session_state["pg_refine_active"] = False
            st.rerun()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def render(ctx: pr.ProviderContext) -> None:
    """Render the refinement workspace for the current result."""
    result_format = _result_format()
    meta = _result_meta(result_format)
    revisions = max(len(_versions()) - 1, 0)

    st.divider()
    caption = f"{meta['label']} · {revisions} revision(s)"
    source = st.session_state.get("pg_source")
    if source:
        caption = f"{caption} · {source}"
    ui.section("Refine prompt", caption)

    left, right = st.columns([1.05, 0.95], gap="large")
    with left:
        _render_chat(ctx, result_format, meta)
    with right:
        _render_current_prompt(result_format, meta)
