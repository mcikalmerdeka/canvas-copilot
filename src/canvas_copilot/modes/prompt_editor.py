"""Cursor-aware prompt editor built with Streamlit Custom Components v2.

Native `st.text_area` exposes only the full string, so Python cannot know where
the caret is. This inline component keeps the selection locally and syncs the
prompt value + caret to Python on blur / Ctrl+Enter (and accepts cursor updates
back from Python after mention insertion).
"""

from __future__ import annotations

from collections.abc import Callable

import streamlit as st

PROMPT_EDITOR_KEY = "image_gen_prompt_editor"

_HTML = """
<div class="prompt-editor">
  <textarea id="prompt-textarea" aria-label="Prompt" spellcheck="true"></textarea>
</div>
"""

_CSS = """
.prompt-editor {
  width: 100%;
}
#prompt-textarea {
  box-sizing: border-box;
  width: 100%;
  min-height: 220px;
  resize: vertical;
  padding: 0.75rem;
  border: 1px solid var(--st-widget-border-color, #d0d7de);
  border-radius: var(--st-base-radius, 0.5rem);
  background: var(--st-background-color, #ffffff);
  color: var(--st-text-color, #1f2328);
  font-family: var(--st-font, sans-serif);
  font-size: var(--st-base-font-size, 1rem);
  line-height: 1.5;
  outline: none;
}
#prompt-textarea::placeholder {
  color: var(--st-gray-color, #6e7781);
}
#prompt-textarea:focus {
  border-color: var(--st-primary-color, #ff4b4b);
  box-shadow: 0 0 0 1px var(--st-primary-color, #ff4b4b);
}
"""

_JS = r"""
export default function (component) {
  const { parentElement, data, setStateValue } = component;
  const textarea = parentElement.querySelector("#prompt-textarea");
  if (!textarea) return;

  // Re-renders reuse the same textarea DOM; abort listeners from the prior pass.
  if (textarea._promptEditorCleanup) {
    textarea._promptEditorCleanup();
  }

  const clampCursor = (cursor, length) => {
    const rawStart = Number(cursor?.start ?? length);
    const rawEnd = Number(cursor?.end ?? rawStart);
    const start = Math.max(0, Math.min(Number.isFinite(rawStart) ? rawStart : length, length));
    const end = Math.max(0, Math.min(Number.isFinite(rawEnd) ? rawEnd : start, length));
    return { start: Math.min(start, end), end: Math.max(start, end) };
  };
  const readSelection = () => clampCursor(
    { start: textarea.selectionStart, end: textarea.selectionEnd },
    textarea.value.length,
  );

  const escapeRegExp = (value) => value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const containsMention = (text, name) => {
    const pattern = new RegExp(
      "(?<![A-Za-z0-9_.@-])@" + escapeRegExp(name) + "(?![A-Za-z0-9_-])(?!\\.[A-Za-z0-9])",
      "i",
    );
    return pattern.test(text);
  };
  const insertMention = (text, name, selection) => {
    const length = text.length;
    let start = Math.max(0, Math.min(Number(selection?.start ?? length), length));
    let end = Math.max(0, Math.min(Number(selection?.end ?? start), length));
    if (start > end) [start, end] = [end, start];
    if (containsMention(text, name)) {
      return { value: text, caret: start };
    }
    const opening = `([{"'`;
    const closing = `.,!?;:)]}"'`;
    const before = text.slice(0, start);
    const after = text.slice(end);
    const prev = before ? before[before.length - 1] : "";
    const next = after ? after[0] : "";
    const prefix = prev && !/\s/.test(prev) && !opening.includes(prev) ? " " : "";
    const suffix = next && !/\s/.test(next) && !closing.includes(next) ? " " : "";
    const insertion = prefix + "@" + name + suffix;
    return { value: before + insertion + after, caret: start + insertion.length };
  };
  const removeMentions = (text, names) => {
    const unique = Array.from(new Set(names.filter(Boolean))).sort(
      (a, b) => b.length - a.length,
    );
    if (!unique.length) return text;
    const alternation = unique.map(escapeRegExp).join("|");
    const source =
      "(?<![A-Za-z0-9_.@-])@(?:" + alternation +
      ")(?![A-Za-z0-9_-])(?!\\.[A-Za-z0-9])";
    if (!new RegExp(source, "i").test(text)) return text;
    let cleaned = text.replace(new RegExp(source, "gi"), "");
    cleaned = cleaned.replace(/[ \t]{2,}/g, " ");
    cleaned = cleaned.replace(/[ \t]+([.,!?;:)])/g, "$1");
    cleaned = cleaned.replace(/([(\[])[ \t]+/g, "$1");
    cleaned = cleaned.replace(/[ \t]+\n/g, "\n");
    cleaned = cleaned.replace(/\n[ \t]+/g, "\n");
    return cleaned.replace(/^[ \t]+|[ \t]+$/g, "");
  };

  const serverValue = String(data?.value ?? "");
  const previousServerValue = textarea.dataset.serverValue;
  textarea.dataset.serverValue = serverValue;
  textarea.placeholder = String(data?.placeholder ?? "");

  let cursor = readSelection();
  if (previousServerValue === undefined || serverValue !== previousServerValue) {
    if (textarea.value !== serverValue) {
      textarea.value = serverValue;
      cursor = clampCursor(data?.cursor, serverValue.length);
      textarea.setSelectionRange(cursor.start, cursor.end);
    } else if (previousServerValue === undefined) {
      cursor = clampCursor(data?.cursor, serverValue.length);
      textarea.setSelectionRange(cursor.start, cursor.end);
    }
    // If textarea.value already matches serverValue, this is the echo of a
    // local commit; keep the user's live caret instead of jumping it.
  }

  let lastCommitted = JSON.stringify({ value: serverValue, cursor });

  // Apply mentions queued by Python (uploads / removals) against the local
  // textarea value and caret, so uncommitted text is never discarded.
  const pendingRemovals = Array.isArray(data?.pending_removals)
    ? data.pending_removals.filter(Boolean)
    : [];
  const pendingNames = Array.isArray(data?.pending_mentions)
    ? data.pending_mentions.filter(Boolean)
    : [];
  const pendingId = String(data?.pending_id ?? "");
  if (
    (pendingNames.length || pendingRemovals.length)
    && textarea.dataset.pendingId !== pendingId
  ) {
    let value = textarea.value;
    let selection = readSelection();
    if (pendingRemovals.length) {
      value = removeMentions(value, pendingRemovals);
      selection = clampCursor(selection, value.length);
    }
    for (const name of pendingNames) {
      const inserted = insertMention(value, name, selection);
      value = inserted.value;
      selection = { start: inserted.caret, end: inserted.caret };
    }
    textarea.value = value;
    textarea.setSelectionRange(selection.start, selection.end);
    textarea.dataset.pendingId = pendingId;
    cursor = selection;
    const payload = { value, cursor };
    lastCommitted = JSON.stringify(payload);
    setStateValue("editor", payload);
  }

  const controller = new AbortController();
  const { signal } = controller;

  const remember = () => { cursor = readSelection(); };
  const commit = () => {
    remember();
    const payload = { value: textarea.value, cursor };
    const serialized = JSON.stringify(payload);
    if (serialized !== lastCommitted) {
      lastCommitted = serialized;
      setStateValue("editor", payload);
    }
  };

  textarea.addEventListener("input", remember, { signal });
  textarea.addEventListener("keyup", remember, { signal });
  textarea.addEventListener("mouseup", remember, { signal });
  textarea.addEventListener("select", remember, { signal });
  textarea.addEventListener("click", remember, { signal });
  textarea.addEventListener("blur", commit, { signal });
  textarea.addEventListener("keydown", (event) => {
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      commit();
    }
  }, { signal });

  // File drop / picker selection can happen without blurring the prompt.
  const isFileInput = (target) =>
    target instanceof HTMLInputElement && target.type === "file";
  document.addEventListener("change", (event) => {
    if (isFileInput(event.target)) commit();
  }, { capture: true, signal });
  document.addEventListener("drop", (event) => {
    const types = event.dataTransfer?.types;
    if (types && Array.from(types).includes("Files")) commit();
  }, { capture: true, signal });

  const cleanup = () => controller.abort();
  textarea._promptEditorCleanup = cleanup;
  return cleanup;
}
"""

_COMPONENT_NAME = "canvas_copilot_prompt_editor"
_PROMPT_EDITOR = st.components.v2.component(
    _COMPONENT_NAME,
    html=_HTML,
    css=_CSS,
    js=_JS,
)


def _editor_component():
    """Return the component callable, re-registering it for a fresh AppTest runtime."""
    global _PROMPT_EDITOR
    from streamlit.runtime import Runtime

    try:
        runtime = Runtime.instance()
    except RuntimeError:
        runtime = None
    registry = getattr(runtime, "bidi_component_registry", None)
    if registry is not None and registry.get(_COMPONENT_NAME) is None:
        _PROMPT_EDITOR = st.components.v2.component(
            _COMPONENT_NAME,
            html=_HTML,
            css=_CSS,
            js=_JS,
        )
    return _PROMPT_EDITOR


def prompt_editor(
    *,
    value: str,
    placeholder: str = "",
    cursor: dict[str, int] | None = None,
    pending_mentions: list[str] | None = None,
    pending_removals: list[str] | None = None,
    pending_id: int = 0,
    key: str = PROMPT_EDITOR_KEY,
    on_change: Callable[[], None] | None = None,
) -> None:
    """Mount the cursor-aware prompt textarea.

    `data` is the source of truth from Python; the component reports back a
    single `editor` state (`{"value": str, "cursor": {"start", "end"}}`) when
    the user commits a change or moves focus away. `pending_mentions` are
    inserted client-side at the live caret before that state is reported.
    """
    _editor_component()(
        key=key,
        data={
            "value": value,
            "placeholder": placeholder,
            "cursor": cursor,
            "pending_mentions": list(pending_mentions or []),
            "pending_removals": list(pending_removals or []),
            "pending_id": pending_id,
        },
        on_editor_change=on_change or (lambda: None),
    )
