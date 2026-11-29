# Prompt Refinement Chat Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an optional post-generation refinement workspace where chat instructions rewrite the current prompt into a complete new version in the same format.

**Architecture:** A pure `prompt_refinement` module owns the refine system/user prompts, history limiting, JSON validation, and the model call. A separate `prompt_refine_view` owns the chat workspace and version history. `prompt_views` gains only the entry button, the workspace branch, and state reset. The existing result/capability/format keys remain the source of truth; `pg_result` always holds the latest revision.

**Tech Stack:** Python 3.14, Streamlit 1.63, OpenAI SDK 3.13, pytest 9.1.

**Spec:** `docs/superpowers/specs/2026-11-27-prompt-refinement-chat-design.md`

## Global Constraints

- No new runtime dependencies.
- Keep `MODES == ("Image Generation", "Prompt Generation")` and both `render(ctx)` entry points.
- Refinement is reachable only from an existing generated result; do not add a fifth capability.
- Keep all existing session keys and the `pending_mode` / `image_gen_prompt` / `pending_handoff_image` handoff contract.
- Every refinement reply is a complete prompt in the same format; no commentary, diffs, or summaries.
- Lock the output format while refining; the current prompt must keep the format it was generated in.
- `format_3` revisions must parse as a JSON object before they are committed.
- Failures, empty output, and invalid JSON never overwrite the current prompt.
- The owner commits; stage changes and stop. Do not run `git commit`.
- Existing offline suite (208 tests) stays green.

## Review Focus

- Opening Refine with no result or stale state must close the workspace and render the normal Prompt Generation layout, never crash.
- A failed, empty, or invalid-JSON revision must keep the previous prompt, keep version history intact, and leave a retryable error visible.
- Back to result must keep the refinement history so reopening Refine resumes rather than silently discarding versions.
- A successful new generation must clear every `pg_refine_*` key; switching capability must close the workspace without clearing the stored result.
- Download and Use in Image Generation must both use the latest revision, and an edit-prompt handoff must still carry the source image.
- Large text prompts and format-3 JSON must render through the existing JSON-fallback path without raising.

---

### Task 1: Refinement pipeline

**Files:**
- Create: `src/canvas_copilot/modes/prompt_refinement.py`
- Modify: `src/canvas_copilot/modes/prompt_generation.py`
- Test: `tests/test_prompt_refinement.py`

**Interfaces:**
- Produces:
  - `prompt_generation.call_model(client, system_prompt: str, user_content: str | list[dict]) -> str` — one Responses API call with the app's model/reasoning/token config, returning cleaned output. `generate_prompt` delegates to it with unchanged behaviour.
  - `prompt_refinement.PIPELINE_REFINE: str = "refine"`
  - `prompt_refinement.REFINEMENT_HISTORY_LIMIT: int = 12`
  - `prompt_refinement.build_refine_system_prompt(result_format: str) -> str`
  - `prompt_refinement.recent_requests(history: Sequence[str]) -> list[str]`
  - `prompt_refinement.build_refine_user_content(current_prompt: str, request: str, history: Sequence[str] = (), image_url: str | None = None) -> str | list[dict]`
  - `prompt_refinement.generate_refined_prompt(client, result_format: str, current_prompt: str, request: str, history: Sequence[str] = (), image_url: str | None = None) -> str`
- Consumes: `prompt_generation.MODEL`, `REASONING_EFFORT`, `MAX_OUTPUT_TOKENS`, `call_model`, `try_parse_json`; `prompt_formats.get_format`, `EDIT_EXEMPLAR`.

- [ ] **Step 1: Write the failing pipeline tests**

Create `tests/test_prompt_refinement.py` with a `RecordingClient` mirroring `tests/test_prompt_generation.py`. Cover:

```python
def test_refine_constants(): assert prf.PIPELINE_REFINE == "refine"; assert prf.REFINEMENT_HISTORY_LIMIT == 12

def test_text_system_prompt_contains_exemplar_and_rewrite_rules():
    # format_1 and format_2: exemplar verbatim, "complete revised prompt", "same format", "do not"

def test_json_system_prompt_demands_a_valid_json_object():  # format_3 contains the JSON output rule

def test_edit_system_prompt_contains_edit_exemplars():  # EDIT_EXEMPLAR verbatim

def test_unknown_format_raises_key_error()

def test_user_content_contains_current_prompt_request_and_history()

def test_user_content_omits_the_history_block_when_empty()

def test_history_keeps_only_the_most_recent_twelve_requests():
    # 15 unique requests: first 3 absent, last 12 present

def test_user_content_attaches_an_image_part_when_a_url_is_given():
    # list[0]["type"] == "input_text"; list[1] == {"type": "input_image", "image_url": url}

def test_generate_refined_prompt_uses_model_configuration_and_cleans_output():
    # model, reasoning, max_output_tokens; fences stripped; system/user content forwarded

def test_blank_current_prompt_and_blank_request_are_rejected_before_the_call()

def test_empty_model_output_is_rejected()

def test_invalid_json_is_rejected_for_format_3_and_valid_json_passes()

def test_generate_refined_prompt_forwards_the_image_url()

def test_start_and_finish_are_logged(caplog)
```

- [ ] **Step 2: Run the new tests to verify they fail**

Run: `uv run pytest tests/test_prompt_refinement.py -q`
Expected: collection error / `AttributeError` because `prompt_refinement` does not exist.

- [ ] **Step 3: Extract `call_model` in `prompt_generation.py`**

Add the public helper and make `generate_prompt` use it. The helper performs exactly the existing `client.responses.create(...)` call and returns `strip_code_fences(extract_output_text(response))`. `generate_prompt` keeps its logging and all payload branches unchanged.

Run: `uv run pytest tests/test_prompt_generation.py -q`
Expected: all existing tests pass.

- [ ] **Step 4: Implement `prompt_refinement.py`**

- `REFINE_SYSTEM_PROMPT_TEMPLATE` uses the selected format exemplar and includes: keep structure, return the same format, change only what the request asks, preserve everything else, adult subjects only, output only the complete prompt, and the existing `JSON_OUTPUT_RULE` / `TEXT_OUTPUT_RULE`.
- `REFINE_EDIT_SYSTEM_PROMPT_TEMPLATE` uses `EDIT_EXEMPLAR`, preserves the edit structure, and treats the attached image as source context.
- `build_refine_user_content` emits `CURRENT PROMPT`, an optional numbered `EARLIER REFINEMENT REQUESTS` block, and `NEW REFINEMENT REQUEST`; it returns a list with an `input_image` part when `image_url` is given.
- `recent_requests` strips blanks and returns the last `REFINEMENT_HISTORY_LIMIT` entries.
- `generate_refined_prompt` rejects blank current prompt/request, calls `build_refine_system_prompt` + `build_refine_user_content`, logs start/finish, calls `pg.call_model`, rejects empty output, and for `format_3` raises `ValueError` when `pg.try_parse_json(revised)` is `None`.

- [ ] **Step 5: Run the pipeline tests and the existing prompt tests**

Run: `uv run pytest tests/test_prompt_refinement.py tests/test_prompt_generation.py -q`
Expected: pass.

- [ ] **Step 6: Stage the task**

```pwsh
git add src/canvas_copilot/modes/prompt_refinement.py src/canvas_copilot/modes/prompt_generation.py tests/test_prompt_refinement.py
```

---

### Task 2: Refine workspace, entry, and successful revision flow

**Files:**
- Create: `src/canvas_copilot/modes/prompt_refine_view.py`
- Modify: `src/canvas_copilot/modes/prompt_views.py`
- Test: `tests/test_prompt_refine_ui.py`

**Interfaces:**
- Produces:
  - `prompt_refine_view.start() -> None` — opens the workspace, initializes version 1 from `pg_result`, and resumes if the stored versions already end at the current prompt.
  - `prompt_refine_view.render(ctx: pr.ProviderContext) -> None` — renders the refine workspace.
- Consumes: `prompt_refinement.generate_refined_prompt` through the module (`prf.generate_refined_prompt`) so tests can monkeypatch it; `prompt_generation.resolve_image_ref`, `try_parse_json`, `result_filename`; `prompt_formats.PROMPT_FORMATS`, `get_format`.
- `prompt_views` consumes `prompt_refine_view.start()` from the result card and `prompt_refine_view.render(ctx)` from `render_mode` when `pg_refine_active` is set and `pg_result_capability` matches the active capability.

- [ ] **Step 1: Write the failing AppTest flow**

Create `tests/test_prompt_refine_ui.py` with the existing `_open_builder` pattern. Fake `pg.generate_prompt` returns `"FAKE PROMPT OUTPUT"`; fake `prf.generate_refined_prompt` returns `"REVISED PROMPT OUTPUT"` and records kwargs. Cover:

```python
def test_result_card_exposes_refine_prompt_button()

def test_refine_button_opens_workspace_with_version_one():
    # pg_refine_active is True; versions == [generated prompt]; chat_input exists;
    # Back / Download / Use in Image Generation buttons exist

def test_sending_an_instruction_revises_the_prompt():
    # kwargs: result_format == "format_1", current_prompt == generated,
    # request == instruction, history == [], image_url is None;
    # pg_result == revised; versions length 2; messages roles ["user", "assistant"];
    # assistant message version == 2; revised prompt visible in the page

def test_back_to_result_then_handoff_uses_the_latest_revision():
    # Back sets pg_refine_active False; result card shows revised;
    # Use in Image Generation sets image_gen_prompt == revised and switches mode

def test_reopening_refine_resumes_the_existing_versions():
    # Back, then Refine again: versions length stays 2, messages stay intact
```

- [ ] **Step 2: Run the new tests to verify they fail**

Run: `uv run pytest tests/test_prompt_refine_ui.py -q`
Expected: fail because the button/workspace does not exist.

- [ ] **Step 3: Implement `prompt_refine_view.py`**

- `start()` sets `pg_refine_active`, initializes `pg_refine_versions` with `{"prompt", "request": "", "label": "Generated prompt"}`, clears `pg_refine_messages`, `pg_refine_error`, and `pg_refine_image_url`. If existing versions end at the current `pg_result`, only set the active flag (resume).
- `render(ctx)` reads `pg_result_format`, resolves the display meta (`"edit"` → `pg.EDIT_RESULT_META`, otherwise `get_format`), renders the section header, then a two-column layout:
  - Left: `st.chat_message` transcript, error above `st.chat_input`, and `_send` on submit. Assistant messages show a short version caption and the full prompt in a collapsed expander.
  - Right: attached source image (when `pg_result_image` exists), current prompt rendered as `st.json` for format 3 (raw fallback), markdown otherwise, raw expander, version history with non-destructive Restore, and Download / Use in Image Generation / Back to result actions.
- `_send` appends the user message, computes history from earlier user messages, resolves/caches the image URL once via `pg.resolve_image_ref`, calls `prf.generate_refined_prompt`, appends the assistant message and new version, updates `pg_result`, and reruns.
- Format 3 current prompts render through `pg.try_parse_json` with the same raw fallback as the result card.

- [ ] **Step 4: Integrate into `prompt_views.py`**

- In `_render_result`, change the action row to three columns and add a **Refine prompt** button that calls `prompt_refine_view.start()` then `st.rerun()`.
- Show `Refined · N revision(s)` when the stored versions contain more than version 1.
- In `render_mode`, before rendering the format control, close a stale workspace when `pg_refine_active` is set but `pg_result` is missing or `pg_result_capability` does not match the active capability. Disable the format selectbox while refining.
- After the capability/format controls, if `pg_refine_active` is still set, call `prompt_refine_view.render(ctx)` and return before the builder/legacy form and result card.

- [ ] **Step 5: Run the new AppTest and the existing builder tests**

Run: `uv run pytest tests/test_prompt_refine_ui.py tests/test_prompt_builder_ui.py tests/test_app_smoke.py -q`
Expected: pass.

- [ ] **Step 6: Stage the task**

```pwsh
git add src/canvas_copilot/modes/prompt_refine_view.py src/canvas_copilot/modes/prompt_views.py tests/test_prompt_refine_ui.py
```

---

### Task 3: Refinement resilience

**Files:**
- Modify: `src/canvas_copilot/modes/prompt_refine_view.py`
- Modify: `src/canvas_copilot/modes/prompt_views.py`
- Test: `tests/test_prompt_refine_ui.py`

**Interfaces:**
- Consumes the Task 2 workspace and entry.
- Produces: failure rollback, non-destructive restore, new-generation reset, and capability-switch close behaviour.

- [ ] **Step 1: Add the failing resilience tests**

```python
def test_failed_revision_keeps_the_previous_prompt_and_shows_an_error():
    # fake raises RuntimeError("boom"); pg_result unchanged; versions length 1;
    # one user message; at.error contains "boom"

def test_empty_revision_is_rejected_without_changing_the_prompt():
    # fake returns ""; previous prompt and versions unchanged; error visible

def test_invalid_json_failure_keeps_the_previous_prompt():
    # generate with format_3; fake raises ValueError("invalid JSON");
    # prompt/versions unchanged; error visible

def test_restore_appends_a_new_version_and_keeps_history():
    # two revisions, then Restore version 1: pg_result == generated prompt;
    # versions length 4; last label == "Restored version 1"

def test_new_generation_clears_every_refinement_key():
    # refine, revise, Back, Generate again: all pg_refine_* keys absent

def test_switching_capability_closes_the_workspace_without_clearing_the_result():
    # refine, switch to Upgrade Prompt: pg_refine_active False; pg_result preserved

def test_missing_result_closes_a_stale_workspace():
    # set pg_refine_active True with no pg_result, then rerun:
    # pg_refine_active becomes False and the builder renders

def test_handoff_carries_the_edit_source_image():
    # set pg_result_image, refine, Use in Image Generation:
    # pending_handoff_image equals the stored image

def test_source_image_is_uploaded_once_per_refine_session(monkeypatch):
    # patch pg.resolve_image_ref, send two instructions with pg_result_image set:
    # the resolver is called once and the cached URL is reused

def test_current_prompt_falls_back_to_raw_for_invalid_json():
    # inject versions whose prompt is not JSON for format_3:
    # the workspace renders an error + raw code, never raises
```

- [ ] **Step 2: Run the new tests to verify they fail**

Run: `uv run pytest tests/test_prompt_refine_ui.py -q`
Expected: the new cases fail until the guards/reset/restore are implemented.

- [ ] **Step 3: Implement the guards**

- `_send` catches every exception, logs with context, stores a readable `pg_refine_error`, and reruns without touching versions or `pg_result`.
- `_send` also rejects a blank revision defensively, so neither the pipeline nor a fake can commit an empty prompt.
- Restore appends `{"prompt": restored, "request": "Restored version N", "label": "Restored version N"}` and updates `pg_result`; it never truncates the list.
- On a successful generation in `prompt_views._handle_generate`, remove `pg_refine_active`, `pg_refine_versions`, `pg_refine_messages`, `pg_refine_error`, and `pg_refine_image_url`.
- The stale-state guard in `render_mode` keeps `pg_result` when closing the workspace on a capability switch.

- [ ] **Step 4: Run the resilience tests and the full offline suite**

Run: `uv run pytest tests/test_prompt_refine_ui.py -q`
Expected: pass.

Run: `uv run pytest -q -m "not integration"`
Expected: all existing + new tests pass.

- [ ] **Step 5: Stage the task**

```pwsh
git add src/canvas_copilot/modes/prompt_refine_view.py src/canvas_copilot/modes/prompt_views.py tests/test_prompt_refine_ui.py
```

---

### Task 4: Documentation and final verification

**Files:**
- Modify: `README.md`
- Modify: `docs/superpowers/specs/2026-11-27-prompt-refinement-chat-design.md` only if implementation reveals a correction.
- Test: full suite + manual launch.

- [ ] **Step 1: Update README**

Add a **Refine Prompt** subsection under Prompt Generation covering: the result-card entry, version 1 as the generated prompt, immediate full-prompt rewrites, version restore, format lock, and the latest-revision handoff. Add `modes/prompt_refinement.py` and `modes/prompt_refine_view.py` to the project layout and the refinement tests to the testing paragraph.

- [ ] **Step 2: Run the full offline suite**

Run: `uv run pytest -q -m "not integration"`
Expected: all tests pass.

- [ ] **Step 3: Run the live integration test only if a key is available**

Run: `uv run pytest -m integration -q`
Expected: pass when `OPENAI_API_KEY` is configured; skip otherwise.

- [ ] **Step 4: Manual launch smoke check**

Run: `uv run streamlit run src/canvas_copilot/app.py --server.headless true --server.port 8502`
Expected: clean startup, no import errors. Open Prompt Generation and confirm the builder and result layout render. If a key is configured, run one real generation and one refinement, confirm the current prompt updates, restore version 1, then return to the result and use the latest prompt. Stop the server.

- [ ] **Step 5: Stage the documentation and report**

```pwsh
git add README.md docs/superpowers/specs/2026-11-27-prompt-refinement-chat-design.md
```

Report the test output, the manual smoke result, and the staged files. Do not commit.
