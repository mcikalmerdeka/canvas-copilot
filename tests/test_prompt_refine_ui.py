"""AppTest coverage for the prompt refinement workspace.

The real app runs with fake generation functions, so these tests exercise the
result-card entry, chat state, version history, and the handoff contract without
touching the network.
"""

from __future__ import annotations

import base64
from pathlib import Path

from streamlit.testing.v1 import AppTest

from canvas_copilot.modes import prompt_generation as pg
from canvas_copilot.modes import prompt_refinement as prf

APP_PATH = Path(__file__).resolve().parents[1] / "src" / "canvas_copilot" / "app.py"

GENERATED = "GENERATED PROMPT"
REVISED = "REVISED PROMPT"
PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def _button(at: AppTest, label: str):
    return next(button for button in at.button if button.label == label)


def _generate_prompt(
    monkeypatch,
    generated: str = GENERATED,
    format_label: str | None = None,
) -> AppTest:
    """Open Prompt Generation, fill the subject, and generate a fake result."""

    def fake_generate(client, capability, format_id=None, **kwargs):
        return generated

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.delenv("EVOLINK_API_KEY", raising=False)
    monkeypatch.setattr(pg, "generate_prompt", fake_generate)

    at = AppTest.from_file(str(APP_PATH))
    at.run(timeout=20)
    at.segmented_control(key="app_mode").set_value("Prompt Generation").run(timeout=20)
    if format_label:
        at.selectbox(key="pg_format").set_value(format_label).run(timeout=20)
    at.text_area(key="pb_subject").set_value("A lone chapel on a ridge.").run(timeout=20)
    _button(at, "Generate Prompt").click().run(timeout=20)
    return at


def _open_refine(
    monkeypatch,
    *,
    generated: str = GENERATED,
    revised: str | list[str] = REVISED,
    error: Exception | None = None,
    format_label: str | None = None,
) -> tuple[AppTest, list[dict]]:
    refine_calls: list[dict] = []
    revised_values = [revised] if isinstance(revised, str) else revised

    def fake_refine(client, result_format, current_prompt, request, history=(), image_url=None):
        refine_calls.append(
            {
                "result_format": result_format,
                "current_prompt": current_prompt,
                "request": request,
                "history": list(history),
                "image_url": image_url,
            }
        )
        if error is not None:
            raise error
        return revised_values[min(len(refine_calls) - 1, len(revised_values) - 1)]

    monkeypatch.setattr(prf, "generate_refined_prompt", fake_refine)

    at = _generate_prompt(monkeypatch, generated, format_label=format_label)
    _button(at, "Refine prompt").click().run(timeout=20)
    return at, refine_calls


def _open_capability(monkeypatch, capability: str, generated: str = GENERATED) -> AppTest:
    """Open Prompt Generation on one legacy capability with a fake model."""

    def fake_generate(client, capability, format_id=None, **kwargs):
        return generated

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.delenv("EVOLINK_API_KEY", raising=False)
    monkeypatch.setattr(pg, "generate_prompt", fake_generate)

    at = AppTest.from_file(str(APP_PATH))
    at.run(timeout=20)
    at.segmented_control(key="app_mode").set_value("Prompt Generation").run(timeout=20)
    at.segmented_control(key="pg_capability").set_value(capability).run(timeout=20)
    return at


def _open_edit_refine(
    monkeypatch,
    *,
    generated: str = "EDIT PROMPT OUTPUT",
    revised: str = "REVISED EDIT PROMPT",
) -> tuple[AppTest, list[dict]]:
    """Run the real Image-Edit form through upload, generation, and Refine."""
    refine_calls: list[dict] = []

    def fake_refine(client, result_format, current_prompt, request, history=(), image_url=None):
        refine_calls.append(
            {
                "result_format": result_format,
                "current_prompt": current_prompt,
                "request": request,
                "history": list(history),
                "image_url": image_url,
            }
        )
        return revised

    monkeypatch.setattr(prf, "generate_refined_prompt", fake_refine)

    at = _open_capability(monkeypatch, "Image-Edit Prompt", generated)
    at.file_uploader[0].upload("source.png", PNG_BYTES, "image/png").run(timeout=20)
    at.text_area(key="pg_edit_request").set_value("Remove the sign.").run(timeout=20)
    _button(at, "Generate Edit Prompt").click().run(timeout=20)
    _button(at, "Refine prompt").click().run(timeout=20)
    return at, refine_calls


def test_result_card_exposes_refine_prompt_button(monkeypatch) -> None:
    at = _generate_prompt(monkeypatch)
    assert not at.exception
    assert any(button.label == "Refine prompt" for button in at.button)


def test_refine_button_opens_workspace_with_version_one(monkeypatch) -> None:
    at, _ = _open_refine(monkeypatch)

    assert not at.exception
    assert at.session_state["pg_refine_active"] is True
    assert at.session_state["pg_refine_versions"] == [
        {"prompt": GENERATED, "request": "", "history": []}
    ]
    assert len(at.chat_input) == 1
    labels = {button.label for button in at.button}
    assert {"Back to result", "Use in Image Generation"} <= labels
    assert [button.label for button in at.download_button] == ["Download prompt"]


def test_sending_an_instruction_revises_the_prompt(monkeypatch) -> None:
    at, calls = _open_refine(monkeypatch)

    at.chat_input[0].set_value("Make the light warmer.").run(timeout=20)

    assert not at.exception
    assert calls == [
        {
            "result_format": "format_1",
            "current_prompt": GENERATED,
            "request": "Make the light warmer.",
            "history": [],
            "image_url": None,
        }
    ]
    assert at.session_state["pg_result"] == REVISED
    versions = at.session_state["pg_refine_versions"]
    assert len(versions) == 2
    assert versions[-1]["prompt"] == REVISED
    messages = at.session_state["pg_refine_messages"]
    assert [message["role"] for message in messages] == ["user", "assistant"]
    assert messages[0]["content"] == "Make the light warmer."
    assert messages[1]["version"] == 2
    assert any(REVISED in block.value for block in at.code)


def test_back_to_result_then_handoff_uses_the_latest_revision(monkeypatch) -> None:
    at, _ = _open_refine(monkeypatch)
    at.chat_input[0].set_value("Make the light warmer.").run(timeout=20)

    _button(at, "Back to result").click().run(timeout=20)

    assert not at.exception
    assert at.session_state["pg_refine_active"] is False
    assert any(REVISED in block.value for block in at.markdown)

    _button(at, "Use in Image Generation").click().run(timeout=20)

    assert not at.exception
    assert at.session_state["image_gen_prompt"] == REVISED
    assert at.session_state["app_mode"] == "Image Generation"


def test_reopening_refine_resumes_the_existing_versions(monkeypatch) -> None:
    at, _ = _open_refine(monkeypatch)
    at.chat_input[0].set_value("Make the light warmer.").run(timeout=20)

    _button(at, "Back to result").click().run(timeout=20)
    _button(at, "Refine prompt").click().run(timeout=20)

    assert not at.exception
    assert at.session_state["pg_refine_active"] is True
    assert len(at.session_state["pg_refine_versions"]) == 2
    assert len(at.session_state["pg_refine_messages"]) == 2


# ---------------------------------------------------------------------------
# Resilience
# ---------------------------------------------------------------------------

def test_failed_revision_keeps_the_previous_prompt_and_shows_an_error(monkeypatch) -> None:
    at, _ = _open_refine(monkeypatch, error=RuntimeError("boom"))

    at.chat_input[0].set_value("Make the light warmer.").run(timeout=20)

    assert not at.exception
    assert at.session_state["pg_result"] == GENERATED
    assert len(at.session_state["pg_refine_versions"]) == 1
    assert len(at.session_state["pg_refine_messages"]) == 1
    assert any("boom" in error.value for error in at.error)


def test_empty_revision_is_rejected_without_changing_the_prompt(monkeypatch) -> None:
    at, _ = _open_refine(monkeypatch, revised="")

    at.chat_input[0].set_value("Make the light warmer.").run(timeout=20)

    assert not at.exception
    assert at.session_state["pg_result"] == GENERATED
    assert len(at.session_state["pg_refine_versions"]) == 1
    assert any("empty revised prompt" in error.value for error in at.error)


def test_invalid_json_failure_keeps_the_previous_prompt(monkeypatch) -> None:
    valid_json = '{"task": "Image Generation", "style": {"mood": "calm"}}'
    at, _ = _open_refine(
        monkeypatch,
        generated=valid_json,
        error=ValueError("invalid JSON; the revision was not applied"),
        format_label="Format 3 · Structured JSON",
    )

    at.chat_input[0].set_value("Make the light warmer.").run(timeout=20)

    assert not at.exception
    assert at.session_state["pg_result"] == valid_json
    assert len(at.session_state["pg_refine_versions"]) == 1
    assert any("invalid JSON" in error.value for error in at.error)


def test_restore_appends_a_new_version_and_keeps_history(monkeypatch) -> None:
    at, _ = _open_refine(monkeypatch, revised=["REVISION ONE", "REVISION TWO"])

    at.chat_input[0].set_value("First change.").run(timeout=20)
    at.chat_input[0].set_value("Second change.").run(timeout=20)
    assert at.session_state["pg_result"] == "REVISION TWO"

    _button(at, "Restore version 1").click().run(timeout=20)

    assert not at.exception
    assert at.session_state["pg_result"] == GENERATED
    versions = at.session_state["pg_refine_versions"]
    assert len(versions) == 4
    assert versions[-2]["prompt"] == "REVISION TWO"
    assert versions[-1]["request"] == "Restored version 1"


def test_new_generation_clears_every_refinement_key(monkeypatch) -> None:
    at, _ = _open_refine(monkeypatch)
    at.chat_input[0].set_value("Make the light warmer.").run(timeout=20)
    _button(at, "Back to result").click().run(timeout=20)

    assert at.text_area(key="pb_subject").value == "A lone chapel on a ridge."

    _button(at, "Generate Prompt").click().run(timeout=20)

    assert not at.exception
    for key in (
        "pg_refine_active",
        "pg_refine_versions",
        "pg_refine_messages",
        "pg_refine_error",
        "pg_refine_image_url",
        "pg_refine_form_state",
    ):
        assert key not in at.session_state, key


def test_switching_capability_closes_the_workspace_without_clearing_the_result(
    monkeypatch,
) -> None:
    at, _ = _open_refine(monkeypatch)

    at.segmented_control(key="pg_capability").set_value("Upgrade Prompt").run(timeout=20)

    assert not at.exception
    assert at.session_state["pg_refine_active"] is False
    assert at.session_state["pg_result"] == GENERATED
    assert any("rough idea" in markdown.value.lower() for markdown in at.markdown)


def test_missing_result_closes_a_stale_workspace(monkeypatch) -> None:
    at = _generate_prompt(monkeypatch)
    at.session_state["pg_refine_active"] = True
    at.session_state["pg_result"] = ""

    at.run(timeout=20)

    assert not at.exception
    assert at.session_state["pg_refine_active"] is False
    assert at.text_area(key="pb_subject")


def test_handoff_carries_an_injected_source_image(monkeypatch) -> None:
    at = _generate_prompt(monkeypatch)
    image = {"bytes": PNG_BYTES, "mime": "image/png", "name": "source.png"}
    at.session_state["pg_result_image"] = image

    _button(at, "Refine prompt").click().run(timeout=20)
    _button(at, "Use in Image Generation").click().run(timeout=20)

    assert not at.exception
    assert at.session_state["image_gen_prompt"] == GENERATED
    assert at.session_state["handoff_image"] == image


def test_source_image_is_uploaded_once_per_refine_session(monkeypatch) -> None:
    at = _generate_prompt(monkeypatch)
    image = {"bytes": PNG_BYTES, "mime": "image/png", "name": "source.png"}
    at.session_state["pg_result_image"] = image

    uploads: list[tuple] = []

    def fake_resolve(*args, **kwargs):
        uploads.append(args)
        return "https://example.test/source.png"

    refine_urls: list[str | None] = []

    def fake_refine(client, result_format, current_prompt, request, history=(), image_url=None):
        refine_urls.append(image_url)
        return REVISED

    monkeypatch.setattr(pg, "resolve_image_ref", fake_resolve)
    monkeypatch.setattr(prf, "generate_refined_prompt", fake_refine)

    _button(at, "Refine prompt").click().run(timeout=20)
    at.chat_input[0].set_value("First change.").run(timeout=20)
    at.chat_input[0].set_value("Second change.").run(timeout=20)

    assert not at.exception
    assert len(uploads) == 1
    assert refine_urls == ["https://example.test/source.png", "https://example.test/source.png"]
    assert at.session_state["pg_refine_image_url"] == {
        "provider": "OpenAI",
        "url": "https://example.test/source.png",
    }


def test_current_prompt_falls_back_to_raw_for_invalid_json(monkeypatch) -> None:
    valid_json = '{"task": "Image Generation"}'
    at = _generate_prompt(
        monkeypatch,
        generated=valid_json,
        format_label="Format 3 · Structured JSON",
    )
    at.session_state["pg_refine_active"] = True
    at.session_state["pg_result_format"] = "format_3"
    at.session_state["pg_refine_versions"] = [
        {"prompt": "not json", "request": "", "history": []}
    ]
    at.session_state["pg_refine_messages"] = []

    at.run(timeout=20)

    assert not at.exception
    assert any("not valid JSON" in error.value for error in at.error)
    assert any("not json" in block.value for block in at.code)


# ---------------------------------------------------------------------------
# Review fixes: edit path, form state, applied history, provider cache
# ---------------------------------------------------------------------------

def test_edit_result_can_open_refine_and_revise(monkeypatch) -> None:
    at, calls = _open_edit_refine(monkeypatch)

    assert not at.exception
    assert at.session_state["pg_result_format"] == "edit"
    assert at.session_state["pg_result_image"]["name"] == "source.png"
    assert any("Image-edit prompt" in caption.value for caption in at.caption)

    at.chat_input[0].set_value("Also remove the sign.").run(timeout=20)

    assert not at.exception
    assert calls[0]["result_format"] == "edit"
    assert calls[0]["image_url"].startswith("data:image/png;base64,")
    assert at.session_state["pg_result"] == "REVISED EDIT PROMPT"
    assert len(at.session_state["pg_refine_versions"]) == 2

    _button(at, "Restore version 1").click().run(timeout=20)
    assert at.session_state["pg_result"] == "EDIT PROMPT OUTPUT"
    assert len(at.session_state["pg_refine_versions"]) == 3

    _button(at, "Use in Image Generation").click().run(timeout=20)
    assert at.session_state["image_gen_prompt"] == "EDIT PROMPT OUTPUT"
    assert at.session_state["handoff_image"]["name"] == "source.png"


def test_upgrade_round_trip_preserves_the_raw_prompt(monkeypatch) -> None:
    at = _open_capability(monkeypatch, "Upgrade Prompt")
    at.text_area(key="pg_raw_prompt").set_value("A rough idea worth keeping.").run(timeout=20)
    _button(at, "Upgrade Prompt").click().run(timeout=20)
    _button(at, "Refine prompt").click().run(timeout=20)
    _button(at, "Back to result").click().run(timeout=20)

    assert not at.exception
    assert at.text_area(key="pg_raw_prompt").value == "A rough idea worth keeping."


def test_edit_round_trip_preserves_the_request_and_source_image(monkeypatch) -> None:
    at, _ = _open_edit_refine(monkeypatch)
    _button(at, "Back to result").click().run(timeout=20)

    assert not at.exception
    assert at.text_area(key="pg_edit_request").value == "Remove the sign."
    # Streamlit cannot restore an uploader widget; the result keeps its source
    # image for refinement and handoff, but a new generation needs a re-upload.
    assert at.session_state["pg_result_image"]["name"] == "source.png"


def test_image_to_prompt_round_trip_preserves_extra_direction(monkeypatch) -> None:
    at = _open_capability(monkeypatch, "Image-to-Prompt")
    at.file_uploader[0].upload("source.png", PNG_BYTES, "image/png").run(timeout=20)
    at.text_input(key="pg_extra_direction").set_value("focus on the lighting").run(timeout=20)
    _button(at, "Generate Prompt").click().run(timeout=20)
    _button(at, "Refine prompt").click().run(timeout=20)
    _button(at, "Back to result").click().run(timeout=20)

    assert not at.exception
    assert at.text_input(key="pg_extra_direction").value == "focus on the lighting"
    assert at.session_state["pg_result_image"]["name"] == "source.png"


def test_send_after_restore_does_not_replay_undone_requests(monkeypatch) -> None:
    at, calls = _open_refine(
        monkeypatch,
        revised=["REVISION ONE", "REVISION TWO", "REVISION THREE"],
    )
    at.chat_input[0].set_value("First change.").run(timeout=20)
    at.chat_input[0].set_value("Second change.").run(timeout=20)
    _button(at, "Restore version 1").click().run(timeout=20)

    at.chat_input[0].set_value("Third change.").run(timeout=20)

    assert not at.exception
    assert calls[-1]["history"] == []
    assert at.session_state["pg_result"] == "REVISION THREE"


def test_failed_turn_is_not_replayed_in_history(monkeypatch) -> None:
    at = _generate_prompt(monkeypatch)
    histories: list[list[str]] = []

    def fake_refine(client, result_format, current_prompt, request, history=(), image_url=None):
        histories.append(list(history))
        if len(histories) == 1:
            raise RuntimeError("boom")
        return REVISED

    monkeypatch.setattr(prf, "generate_refined_prompt", fake_refine)
    _button(at, "Refine prompt").click().run(timeout=20)
    at.chat_input[0].set_value("Failed change.").run(timeout=20)
    at.chat_input[0].set_value("Good change.").run(timeout=20)

    assert not at.exception
    assert histories == [[], []]


def test_version_history_shows_the_request_that_produced_each_revision(monkeypatch) -> None:
    at, _ = _open_refine(monkeypatch, revised=["REVISION ONE", "REVISION TWO"])
    at.chat_input[0].set_value("First change.").run(timeout=20)
    at.chat_input[0].set_value("Second change.").run(timeout=20)

    captions = [caption.value for caption in at.caption]
    assert any("First change." in caption for caption in captions)
    assert any("Second change." in caption for caption in captions)


def test_provider_switch_reuploads_the_source_image(monkeypatch) -> None:
    at = _generate_prompt(monkeypatch)
    image = {"bytes": PNG_BYTES, "mime": "image/png", "name": "source.png"}
    at.session_state["pg_result_image"] = image

    providers_seen: list[str] = []

    def fake_resolve(ctx, *args, **kwargs):
        providers_seen.append(ctx.provider_id)
        return f"url-{ctx.provider_id}"

    refine_urls: list[str | None] = []

    def fake_refine(client, result_format, current_prompt, request, history=(), image_url=None):
        refine_urls.append(image_url)
        return REVISED

    monkeypatch.setattr(pg, "resolve_image_ref", fake_resolve)
    monkeypatch.setattr(prf, "generate_refined_prompt", fake_refine)

    _button(at, "Refine prompt").click().run(timeout=20)
    at.chat_input[0].set_value("First change.").run(timeout=20)
    assert providers_seen == ["OpenAI"]
    assert refine_urls[-1] == "url-OpenAI"

    monkeypatch.setenv("EVOLINK_API_KEY", "test-key")
    at.radio(key="app_provider").set_value("Evolink").run(timeout=20)
    at.chat_input[0].set_value("Second change.").run(timeout=20)

    assert not at.exception
    assert providers_seen == ["OpenAI", "Evolink"]
    assert refine_urls[-1] == "url-Evolink"


def test_failed_send_clears_the_cached_image_url(monkeypatch) -> None:
    at = _generate_prompt(monkeypatch)
    at.session_state["pg_result_image"] = {
        "bytes": PNG_BYTES,
        "mime": "image/png",
        "name": "source.png",
    }
    monkeypatch.setattr(pg, "resolve_image_ref", lambda *args, **kwargs: "url-OpenAI")

    def fake_refine(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(prf, "generate_refined_prompt", fake_refine)
    _button(at, "Refine prompt").click().run(timeout=20)
    at.chat_input[0].set_value("Fail.").run(timeout=20)

    assert not at.exception
    assert "pg_refine_image_url" not in at.session_state
