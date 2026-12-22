# Image Prompt @Mentions — Design Spec

**Date:** 2026-12-23
**Status:** Approved design, ready for implementation planning

## Problem

In Image Generation, reference images are uploaded in a separate card from the prompt. Evolink receives the images as an ordered URL list plus free-form prompt text, so a prompt such as "change the character in this anime character image ... with this chisato character in the character sheet reference" does not tell the model which attached image is which. Users need a ChatGPT/Claude-style way to point at a specific attached image directly from the prompt using an `@filename` mention.

## Goals

- Let users drag/drop reference images into the prompt composer and refer to them inline as `@filename`.
- Resolve mentions to explicit, model-readable positional references before the request is sent to Evolink.
- Keep uploaded references and prompt text attached across image-model switches.
- Block generation with a clear warning when the prompt mentions an image that is not attached.
- Keep the app Streamlit-native with no new dependencies or custom JavaScript components.

## Non-goals

- Dragging files directly onto the prompt editor (the native uploader remains the drop target; rejected to avoid a second file-transfer path).
- Preserving references across switching between the app's two modes.
- Changing Prompt Generation mode or the Prompt Refinement workspace.
- Automatically editing prompts handed off from Prompt Generation.
- Changing `generate_images` or Evolink's request schema; resolution happens before calling it.

## User experience

### Unified prompt composer

The left column of Image Generation becomes one bordered card titled **Prompt** instead of separate **Prompt** and **Reference images** cards.

From top to bottom inside the card:

1. Prompt guidance caption and a cursor-aware Custom Components v2 prompt editor (`modes/prompt_editor.py`, component key `image_gen_prompt_editor`), with canonical prompt text in `st.session_state["image_gen_prompt"]`.
2. Model-aware reference caption describing the drag-and-drop upload zone and the current model's reference limit.
3. The existing `st.file_uploader` (`key="image_gen_reference_files"`, accepting PNG/JPG/JPEG/WEBP, multiple files) directly beneath the prompt. Its default drag-and-drop / browse UI is the drop target.
4. Preview grid for uploaded reference images. Each preview shows the image, its filename, and a clickable `@filename` button.
5. If an image was handed off from Prompt Generation (or already stored in `handoff_image`), its preview appears below a divider with its own `@filename` button and the existing **Remove attached image** button.

The prompt caption explains that `@filename` points to a specific reference image; e.g. "Describe the image you want. Type @filename to point at a specific reference image."

### Adding references and mentions

- **New uploads auto-insert:** when a user drops/selects new file(s), each filename is appended once to the end of the prompt as `@filename` if that mention is not already present. Existing prompt text and spacing are preserved; tokens are separated by a single space. The user can move the token anywhere in the sentence afterward.
- **Click-to-insert chips:** every attached reference (uploaded or handed off) has a `@filename` button. Clicking appends the mention to the end of the prompt if absent. When the mention is already present in the prompt, the button is disabled.
- **Handoff images:** arriving from Prompt Generation attaches the image but never rewrites the prompt automatically. Its `@filename` button still works. Handoff images remain attached until removed.
- **Removing references:** removing an attached upload (via the uploader's file-remove button) or the handed-off image automatically removes every boundary-valid `@filename` mention for that reference from the prompt and tidies leftover whitespace. A name still attached through another reference is not removed. Mentions typed manually without ever attaching a file remain subject to the unmatched-mention validation.
- **Multiple files:** tokens are appended in upload order. Re-uploading a file whose mention is still in the prompt does not duplicate the token.

### Model switching

Switching the image model keeps the uploaded reference files, the prompt text, and any `@filename` mentions in place. No new tokens are inserted during a model switch.

## Mention syntax and resolution

### Syntax

- A mention is `@` immediately followed by the complete attached filename, e.g. `@anime_chara.png`.
- Matching is case-insensitive; the replacement uses the filename's canonical uploaded casing.
- Filenames containing spaces and regex metacharacters are supported as complete filenames.
- A mention must not be preceded by `[A-Za-z0-9_.@-]` and must not be followed by `[A-Za-z0-9_-]` or `.` followed by an alphanumeric character. This prevents email false positives and partial matches while allowing punctuation such as `@ref.png.` at the end of a sentence.
- When one attached filename is a prefix/suffix of another, the longest matching filename wins.
- An **unmatched mention** is an `@filename.ext`-style token (no whitespace, starts alphanumeric, extension 2–8 alphanumeric characters) that does not match any attached filename. Plain `@handle` text and email addresses are not unmatched mentions.
- Duplicate attached filenames are allowed: `@name` maps to the first attached reference with that name; all attached images are still sent in order.

### Ordering

Mention ordinals follow the exact order of `collect_input_records`: the handoff image (if present) is reference image 1, followed by uploaded references in uploader order. This is also the order in which `generate_images` uploads them and sends `image_urls` to Evolink.

### Resolution

Before calling `generate_images`, every known mention is replaced with:

```text
reference image N (canonical_filename)
```

where `N` is its 1-based position in the ordered reference list. Every occurrence of the same mention resolves to the same reference.

Example — names `["anime_chara.png", "character_ref.png"]`:

```text
change the character in this anime character image @anime_chara.png with this chisato character in the character sheet reference @character_ref.png. follow the same style as the character image @anime_chara.png
```

resolves to:

```text
change the character in this anime character image reference image 1 (anime_chara.png) with this chisato character in the character sheet reference reference image 2 (character_ref.png). follow the same style as the character image reference image 1 (anime_chara.png)
```

- Resolution applies to every image model, including Midjourney (whose `build_model_prompt` still prepends the ordered reference URLs).
- Attached images that are not mentioned are still sent unchanged, preserving current behavior.
- The resolved prompt is what is sent to Evolink and what is stored in `last_prompt` / shown under **Prompt used**.
- Midjourney's existing 2048-character prompt budget is checked against the resolved prompt (plus its prepended URLs / `--ar` flag, as today).

### Validation

If `missing_mentions(prompt, names)` is non-empty, `_generate` shows this warning and returns without uploading or calling Evolink:

```text
Prompt references @ghost.png but no attached reference image matches. Attach the matching image or remove the mention before generating.
```

Multiple missing tokens are joined with `, ` in the order they first appear. Existing reference-count validation still runs first; if both fail, the count warning is shown.

## Architecture

### New pure helper module: `src/canvas_copilot/modes/prompt_mentions.py`

All mention formatting, matching, insertion, validation, and resolution live here so they are testable without Streamlit.

```python
def mention_token(name: str) -> str
def contains_mention(prompt: str, name: str) -> bool
def append_mention(prompt: str, name: str) -> str
def append_new_mentions(prompt: str, names: Sequence[str]) -> str
def missing_mentions(prompt: str, names: Sequence[str], known_names: Sequence[str] = ()) -> list[str]
def resolve_mentions(prompt: str, names: Sequence[str]) -> str
```

Behavior contracts:

- `mention_token(name)` returns `"@" + name`.
- `contains_mention(prompt, name)` returns whether a boundary-valid, case-insensitive `@name` mention occurs in `prompt`.
- `append_mention(prompt, name)` returns `prompt` unchanged when the mention already exists; otherwise appends the token to the end separated by one space (`prompt.rstrip() + " " + token`), or returns just the token when `prompt.strip()` is empty.
- `append_new_mentions(prompt, names)` applies `append_mention` for each name in order.
- `missing_mentions(prompt, names, known_names=())` returns unique unmatched mentions including the `@` prefix, in first-appearance order, preserving the first spelling. Known attached names are excluded case-insensitively. `known_names` are filenames previously attached in the composer session; mentions of those still in the prompt count as missing once they are no longer in `names`, covering filenames with spaces, punctuation, and non-ASCII characters that the generic unknown-token regex cannot parse.
- `resolve_mentions(prompt, names)` replaces all known mentions in one pass with `reference image N (name)` using the first index for duplicate names; unknown tokens and all other text stay intact. Each canonical filename uses its own named capture group so Unicode case-insensitive matches (for example `İ`/`ı`) resolve to the matched branch without re-deriving a casefold key.

### New cursor-aware prompt editor: `src/canvas_copilot/modes/prompt_editor.py`

Native `st.text_area` exposes only the full string, so Python cannot know where the caret is. An inline Custom Components v2 component renders the prompt textarea, tracks `selectionStart`/`selectionEnd`, syncs `value` + `cursor` to Python via a single `editor` state on blur / Ctrl+Enter, and reconciles external Python value/cursor updates without overwriting local uncommitted text. Uploads queue `pending_mentions` with a batch id; the component inserts them client-side at the live caret (matching Python `insert_mention` spacing rules), then reports the updated value + cursor so canonical `image_gen_prompt` stays in sync. Chip clicks insert via Python using the last synced `ig_prompt_cursor` (or append at end when unknown).

### View and state changes: `src/canvas_copilot/modes/image_views.py`

- Replace `_render_prompt_card` + `_render_reference_card` with one composer card; keep the existing widget keys `image_gen_prompt` and `image_gen_reference_files`.
- Add callback `_on_reference_upload_change()` on the uploader. It reads the keyed uploader value, compares `UploadedFile.file_id`s against `st.session_state["ig_reference_synced_ids"]` and tracks id-to-name state in `ig_reference_file_names`: newly seen filenames are queued in `ig_pending_mentions` (inserted by the editor at the live local caret), while filenames of removed uploads are queued in `ig_pending_removals` unless another active reference still has that name. Removed ids leave the stored list so re-uploading a file counts as new again (duplicate protection comes from `append_mention`). Uploaded and handed-off filenames are also recorded in `st.session_state["ig_reference_known_names"]` so manual leftover mentions of unusual filenames stay validatable.
- Add callback `_on_prompt_editor_change()` that copies the editor's committed `value`/`cursor` into `image_gen_prompt`/`ig_prompt_cursor` and clears processed pending mentions.
- Add callback `_insert_mention(name: str)` used by each `@filename` button; it inserts at `ig_prompt_cursor` via `insert_mention` (replacing any selection) and updates the cursor.
- Render the reference controls before the prompt editor in script order (while preserving prompt-above-references visual order via Streamlit containers/placeholders), and pass the current cursor/pending mentions down through component `data`.
- Keep model-switch persistence: uploader `help`/caption may change with the model, but uploader `key`, `type`, `accept_multiple_files`, and `max_upload_size` stay constant.
- Add the model-aware reference caption using `spec.label` and `spec.max_reference_images`; preserve the Midjourney note when `spec.references_in_prompt` is true.

### Request flow: `_generate` in `image_views.py`

After collecting `input_records` and validating reference count:

1. `names = [record["name"] for record in input_records]`
2. Check `missing_mentions(cleaned_prompt, names, st.session_state.get("ig_reference_known_names", []))` and stop with the warning above if non-empty.
3. `resolved_prompt = resolve_mentions(cleaned_prompt, names)`
4. Pass `resolved_prompt` to `ig.generate_images(...)`.
5. Store `st.session_state["last_prompt"] = resolved_prompt`.

`modes/image_generation.py` needs no API change; `collect_input_records`, `validate_reference_count`, and `generate_images` keep their signatures.

### Documentation

Update the Image Generation feature bullet in `README.md` to mention the unified composer, drag/drop reference uploads, `@filename` mentions, positional resolution, and unmatched-mention validation.

## Edge cases

- Prompt with no mentions and attached references behaves exactly as before.
- Prompt with mentions but no attached references blocks with every unmatched mention listed.
- Removing a file removes its mention tokens from the prompt automatically; manually typed mentions of never-attached filenames still block until fixed.
- Mention matching handles case differences, spaces, regex metacharacters, sentence punctuation after the filename, and overlapping names.
- Repeated mentions of one reference all resolve to the same ordinal.
- Handoff + uploaded references: handoff is always reference image 1; no auto-insert on handoff arrival.
- Empty prompt still triggers the existing "Please enter a prompt" warning before mention validation.

## Testing

- **Unit tests** (`tests/test_prompt_mentions.py`): token formatting; contains matching (case, spaces, punctuation, word boundaries, email false positive, overlapping filenames); append behavior (empty prompt, non-empty prompt, duplicates, multiple names); missing mention detection (unique, first-appearance order, case-insensitive known exclusion, plain @handle/email ignored); resolution (single/multiple/repeated mentions, canonical casing, longest match, duplicate filenames first index, unknown tokens untouched, ordering).
- **AppTest coverage** (in `tests/test_image_generation.py`):
  - Uploading a reference auto-appends `@filename` once at the end of existing prompt text.
  - Clicking an attached reference's `@filename` button inserts the mention; button is disabled when already present.
  - References and prompt survive model switches without duplicate mention insertion.
  - Handoff image stays attached without prompt rewrite and its `@filename` button works.
  - Removing an upload/handoff removes its `@filename` mention from the prompt and preserves surrounding text.
  - Generation after model switch sends the resolved prompt (`reference image 1 (reference.png)`) in the Evolink payload and `last_prompt`.
  - Handoff + upload ordering maps to `reference image 1` for handoff and `reference image 2` for the upload.
  - Existing offline suite passes: `uv run pytest -m "not integration" -q`.

## Acceptance criteria

- [ ] Prompt and references share one native composer card; dragging/uploading images works via the uploader inside it.
- [ ] New uploads append `@filename` once at the end of the prompt; existing prompt text is preserved.
- [ ] Every attached reference (uploaded or handed off) has a working `@filename` insert button that is disabled when already mentioned.
- [ ] Model switches preserve uploaded references, prompt, and mentions with no duplicates.
- [ ] `@filename` tokens resolve to `reference image N (filename)` in the Evolink payload and under **Prompt used**.
- [ ] Unmatched `@filename` mentions block Generate with a clear warning naming the tokens and make no upload/API calls.
- [ ] Handoff images are reference image 1 when combined with uploads and are not auto-mentioned.
- [ ] Midjourney's 2048-character budget is enforced against the resolved prompt.
- [ ] README documents the new composer/mention behavior.
- [ ] Full offline test suite passes (`uv run pytest -m "not integration" -q`).
