# Prompt Refinement Chat — Design

**Date:** 2026-11-27
**Status:** Approved by owner
**Scope:** Canvas Copilot Streamlit app (`src/canvas_copilot`)

## Goal

Add an optional refinement stage to Prompt Generation. After a prompt is generated,
the owner can open a focused workspace where they chat instructions ("make the
lighting warmer, keep the pose", "remove the second person", "tighten the framing")
and receive a complete revised prompt in the same format. The latest revision can be
downloaded or handed to Image Generation exactly like the original result.

The refinement stage is a **conversational editor**, not a discussion partner: every
message is an edit instruction and every reply is a full revised prompt.

## Non-goals

- No fifth capability tab; refinement is only reachable from a generated result.
- No pasted-prompt entry point in this iteration.
- No changes to image-generation payloads, model menus, or providers.
- No model-written explanations, diffs, or change summaries inside the chat.
- No branching conversation tree. Version history is linear.
- No new runtime dependencies.

## User flow

1. Generate a prompt through any existing capability (Builder, Upgrade,
   Image-to-Prompt, Image-Edit).
2. The result card gains a third action: **Refine prompt**.
3. Pressing it opens the Refine workspace. The generated prompt becomes version 1.
4. The left column shows the chat; the right column shows the current prompt,
   revision count, version history, and actions.
5. Type an instruction. The app appends the message, calls `gpt-6-luna`, and on
   success appends a new version and updates the current prompt. The conversation
   and versions survive Streamlit reruns.
6. **Back to result** returns to the normal result card, which now shows the latest
   revision. Builder and legacy text inputs are restored; the uploader field is
   cleared, while the result keeps its source image.
7. **Download** and **Use in Image Generation** always act on the latest revision.
   For an edit prompt, the source image remains attached to the handoff.
8. A successful new generation clears the refinement session. Switching
   capability closes the Refine workspace but keeps the stored result; switching
   back to the matching capability allows refinement to start again.
9. The output format is locked while refining. To change format, go back and
   generate again.

## Chat contract

- Capability code: `PIPELINE_REFINE = "refine"`.
- Every turn sends:
  - the current full prompt;
  - the current version's applied refinement requests, capped at the most recent
    12 (the current prompt already contains all applied changes, so full
    historical prompts are not resent). Restored versions carry their own
    applied lineage, and failed turns are never added;
  - the new instruction;
  - for image-derived results, the stored source image as reference context.
- The system prompt reuses the same exemplar as the result's format and adds hard
  rules: preserve structure, change only what the request asks for, preserve
  everything else, keep subjects clearly adult, and return only the complete
  revised prompt.
- `format_1` and `format_2` return plain text; `format_3` must return a valid JSON
  object; edit prompts use the dedicated edit exemplars.
- `format_3` revisions are parsed before commit. Invalid JSON rejects the revision
  and keeps the previous prompt.
- Empty model output rejects the revision.
- API errors reject the revision; the chat keeps the user message and shows a
  retryable error above the input.

## UI

### Entry

The existing result action row becomes three columns: Download, Use in Image
Generation, Refine prompt. Refine is a secondary button with a material icon.

### Refine workspace

- Section header: "Refine prompt" with the format label and revision count.
- Left column: chat transcript (`st.chat_message`) plus `st.chat_input`.
  - User messages render as text.
  - Assistant messages render a short revision line and the full revised prompt
    inside a collapsed expander.
  - The first view shows a short instruction explaining that every message
    rewrites the prompt and version 1 is the generated prompt.
  - An error from the last failed turn renders above the input.
- Right column:
  - Current prompt rendered in its format (JSON tree for format 3, markdown for
    text).
  - Attached source image preview when the result came from an uploaded image.
  - Version history in an expander. Each entry shows its version number, the
    request that produced it (or "Generated prompt"), a shortened preview, and a
    Restore button.
  - Actions: Download, Use in Image Generation, Back to result.
- Restore is non-destructive: it appends a new version containing the restored
  prompt instead of deleting later versions.

## State

| Key | Purpose |
|---|---|
| `pg_refine_active` | Whether the Refine workspace is open |
| `pg_refine_versions` | Linear list of `{prompt, request, history}`; index 0 is the generated prompt and `history` is that version's applied-request lineage |
| `pg_refine_messages` | Chat transcript of `{role, content, version?}` |
| `pg_refine_error` | Last failed revision message, rendered above the chat input |
| `pg_refine_image_url` | Provider-keyed cache of the uploaded source-image URL; re-resolved on a provider switch or after a failed send |
| `pg_refine_form_state` | Snapshot of the builder and legacy text inputs, restored when the workspace closes. File uploaders are not restorable through session state; the result's source image remains in `pg_result_image` for refinement and handoff. |

On a successful generation, all six keys are removed before the new result is
stored.

## Files

| File | Responsibility |
|---|---|
| `src/canvas_copilot/modes/prompt_refinement.py` | Pure refine pipeline: constants, system/user prompt builders, history limiting, JSON validation, `generate_refined_prompt` |
| `src/canvas_copilot/modes/prompt_refine_view.py` | Refine workspace UI: transcript, chat input, current prompt, versions, actions |
| `src/canvas_copilot/modes/prompt_views.py` | Refine entry button, workspace branch, state reset on generation |
| `src/canvas_copilot/modes/prompt_generation.py` | Shared response helper only if needed to avoid duplicating model config/output cleaning |
| `tests/test_prompt_refinement.py` | Pure pipeline tests |
| `tests/test_prompt_refine_ui.py` | AppTest flow tests |
| `README.md` | Document the refinement stage |

## Error handling

- Blank current prompt or instruction: no API call; show a warning.
- API/SDK failure: log with context, keep the previous prompt and versions, show a
  retryable error; the failed request is not added to the applied history.
- Empty output: reject the revision, keep the previous prompt.
- Invalid JSON for format 3: reject the revision, keep the previous prompt.
- Missing result or stale state: close the workspace and return to the normal
  Prompt Generation layout.

## Verification

- `uv run pytest -q -m "not integration"` green; existing 208 tests unchanged.
- Pure tests cover prompt construction, history limiting, image parts, JSON
  rejection, and empty-output rejection.
- AppTest covers entry, a successful revision, failure rollback, version restore,
  back-to-result, handoff of the latest prompt, and reset on new generation.
- Manual launch: `uv run streamlit run src/canvas_copilot/app.py` starts cleanly and
  both modes still render.

## Risks & mitigations

- **`prompt_views.py` growth**: refinement UI lives in its own module; the existing
  view gains only the entry button and one branch.
- **Format drift during refinement**: the format is locked, the exemplar is
  injected every turn, and format 3 is validated before commit.
- **Unbounded chat history**: only the most recent 12 requests are sent; the
  current prompt carries applied state.
- **Evolink upload cost**: the source image is uploaded once per refine session
  and the URL is cached in session state.
- **Lost work on failure**: versions are append-only and failures never overwrite
  the current prompt.
- **Builder and legacy form state loss when the workspace unmounts the forms**:
  text and select values are snapshotted on entry and restored on exit. File
  uploaders cannot be restored through Streamlit's session state; the result's
  source image stays attached for refinement and handoff, and a new generation
  needs a fresh upload.
