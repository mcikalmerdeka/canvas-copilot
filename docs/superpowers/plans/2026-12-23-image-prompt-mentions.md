# Image Prompt @Mentions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a unified native Image Generation prompt composer where dropped/uploaded reference images are referenced inline as `@filename`, resolved to ordered positional references before sending to Evolink, and validated for unmatched mentions.

**Architecture:** New pure helper module `modes/prompt_mentions.py` owns mention formatting, matching, insertion, missing-mention detection, and ordered resolution. `modes/image_views.py` merges the prompt/reference cards into one composer, uses widget callbacks to auto-insert and click-insert tokens into `image_gen_prompt` before the textarea renders, and resolves/validates in `_generate` before calling the unchanged `image_generation.generate_images`.

**Tech Stack:** Python 3.14+, Streamlit 1.63 (`st.text_area`, `st.file_uploader`, `st.button`, `streamlit.testing.v1.AppTest`), pytest.

**Spec:** `docs/superpowers/specs/2026-12-23-image-prompt-mentions-design.md`

## Global Constraints

- No new dependencies and no custom JavaScript/Streamlit components; stay Streamlit-native.
- Preserve widget keys `image_gen_prompt`, `image_gen_reference_files`, and session key `handoff_image`; add only `ig_reference_synced_ids`.
- Mention syntax: `@` + complete attached filename; matching is case-insensitive and boundary-valid; resolution is exactly `reference image N (canonical_filename)` with 1-based N in `collect_input_records` order (handoff first, then uploads).
- Attached images that are not mentioned are still sent; `generate_images`, `collect_input_records`, and `validate_reference_count` signatures stay unchanged.
- Unmatched-mention warning copy: `Prompt references {tokens} but no attached reference image matches. Attach the matching image or remove the mention before generating.` (`tokens` joined by `, `).
- Per repo `AGENTS.md`, leave commits to the owner unless the execution request explicitly authorizes committing; stage the listed files if commits are not authorized.

## Review Focus

- Overlapping/substring filenames and sentence punctuation/email-like text: `@ref.png.bak` must not resolve as `@ref.png`, `use @ref.png.` must resolve, and `name@ref.png` / `name@domain.com` must not be treated as mentions. Covered by Task 1 tests.
- Filenames containing spaces, regex metacharacters, and differing case must resolve to the canonical uploaded filename. Covered by Task 1 tests.
- Removing an uploaded reference while its `@filename` stays in the prompt must block Generate with the missing-mention warning and no generation calls. Covered by Task 3 test.
- Handoff + uploaded references combined must resolve handoff as reference image 1 and upload as reference image 2 in real payload order; handoff must not auto-insert a token. Covered by Task 2 + Task 3 tests.
- A resolved @mention prompt that exceeds Midjourney's 2048-character budget must fail via the existing budget error and never create a generation task. Covered by Task 3 test.

---

### Task 1: Pure mention helpers

**Files:**
- Create: `src/canvas_copilot/modes/prompt_mentions.py`
- Create: `tests/test_prompt_mentions.py`

**Interfaces:**
- Consumes: none.
- Produces:
  - `mention_token(name: str) -> str`
  - `contains_mention(prompt: str, name: str) -> bool`
  - `append_mention(prompt: str, name: str) -> str`
  - `append_new_mentions(prompt: str, names: Sequence[str]) -> str`
  - `missing_mentions(prompt: str, names: Sequence[str]) -> list[str]`
  - `resolve_mentions(prompt: str, names: Sequence[str]) -> str`

- [ ] **Step 1: Write failing tests in `tests/test_prompt_mentions.py`**

```python
from __future__ import annotations

from canvas_copilot.modes import prompt_mentions as pm


class TestMentionToken:
    def test_formats_at_filename(self) -> None:
        assert pm.mention_token("anime_chara.png") == "@anime_chara.png"


class TestContainsMention:
    def test_matches_case_insensitively(self) -> None:
        assert pm.contains_mention("use @ANIME_CHARA.PNG here", "anime_chara.png")

    def test_supports_spaces_and_regex_characters_in_filenames(self) -> None:
        name = "my photo (1).png"
        assert pm.contains_mention("use @my photo (1).png here", name)

    def test_requires_boundaries(self) -> None:
        assert not pm.contains_mention("email me at name@ref.png", "ref.png")
        assert not pm.contains_mention("@ref.png.backup", "ref.png")
        assert pm.contains_mention("use @ref.png. done", "ref.png")


class TestAppendMention:
    def test_appends_to_non_empty_prompt(self) -> None:
        assert pm.append_mention("a quiet harbor", "ref.png") == "a quiet harbor @ref.png"

    def test_empty_prompt_gets_only_token(self) -> None:
        assert pm.append_mention("   ", "ref.png") == "@ref.png"

    def test_does_not_duplicate_existing_mention_case_insensitively(self) -> None:
        prompt = "use @Ref.PNG here"
        assert pm.append_mention(prompt, "ref.png") == prompt

    def test_appends_only_missing_tokens_in_order(self) -> None:
        prompt = "use @one.png"
        assert pm.append_new_mentions(prompt, ["one.png", "two.png"]) == "use @one.png @two.png"


class TestMissingMentions:
    def test_lists_unique_unmatched_tokens_in_first_appearance_order(self) -> None:
        prompt = "use @ghost.png and @missing.jpg and @ghost.png"
        assert pm.missing_mentions(prompt, ["real.png"]) == ["@ghost.png", "@missing.jpg"]

    def test_known_mentions_are_not_missing(self) -> None:
        assert pm.missing_mentions("use @Real.PNG and @other.png", ["real.png"]) == ["@other.png"]

    def test_ignores_plain_handles_and_emails(self) -> None:
        prompt = "ping @handle or name@domain.com about @ref.png"
        assert pm.missing_mentions(prompt, ["ref.png"]) == []

    def test_detects_unknown_longer_name_that_starts_with_known_name(self) -> None:
        assert pm.missing_mentions("use @ref.png.bak", ["ref.png"]) == ["@ref.png.bak"]


class TestResolveMentions:
    def test_resolves_every_mention_to_positional_reference(self) -> None:
        prompt = (
            "change the character in this anime character image @anime_chara.png "
            "with this chisato character in the character sheet reference @character_ref.png. "
            "follow the same style as the character image @anime_chara.png"
        )
        assert pm.resolve_mentions(prompt, ["anime_chara.png", "character_ref.png"]) == (
            "change the character in this anime character image "
            "reference image 1 (anime_chara.png) with this chisato character in the "
            "character sheet reference reference image 2 (character_ref.png). "
            "follow the same style as the character image reference image 1 (anime_chara.png)"
        )

    def test_uses_canonical_filename_casing_and_keeps_sentence_period(self) -> None:
        assert pm.resolve_mentions("use @REF.PNG.", ["ref.png"]) == "use reference image 1 (ref.png)."

    def test_longest_matching_filename_wins(self) -> None:
        assert pm.resolve_mentions(
            "use @image.png.bak", ["image.png", "image.png.bak"]
        ) == "use reference image 2 (image.png.bak)"

    def test_supports_spaces_and_regex_metacharacters(self) -> None:
        name = "my photo (1).png"
        assert pm.resolve_mentions(f"use @{name}", [name]) == (
            "use reference image 1 (my photo (1).png)"
        )

    def test_duplicate_names_map_to_first_reference(self) -> None:
        assert pm.resolve_mentions("use @ref.png", ["ref.png", "ref.png"]) == (
            "use reference image 1 (ref.png)"
        )

    def test_unknown_tokens_and_non_mentions_stay_intact(self) -> None:
        prompt = "email name@ref.png, keep @ghost.png, and @handle"
        assert pm.resolve_mentions(prompt, ["ref.png"]) == prompt
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_prompt_mentions.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'canvas_copilot.modes.prompt_mentions'`.

- [ ] **Step 3: Implement the six functions in `src/canvas_copilot/modes/prompt_mentions.py`**

Implement the exact signatures from Interfaces using `re` and `collections.abc.Sequence` only:

- `mention_token(name)` -> `f"@{name}"`.
- Build a boundary-aware case-insensitive known-mention regex for one name: `(?<![A-Za-z0-9_.@-])@` + `re.escape(name)` + `(?![A-Za-z0-9_-])(?!\.[A-Za-z0-9])`.
- `contains_mention` uses that regex with `re.ignorecase`.
- `append_mention`: return prompt unchanged when `contains_mention`; return token when `not prompt.strip()`; otherwise `f"{prompt.rstrip()} {token}"`.
- `append_new_mentions`: fold `append_mention` over names in order.
- `missing_mentions`: first blank out known mentions with `re.sub(known_pattern, " ", prompt, flags=re.IGNORECASE)` (all attached names, escaped, longest first), then find generic `@filename.ext` tokens with `(?<![A-Za-z0-9_.@-])@[A-Za-z0-9][A-Za-z0-9._-]*\.[A-Za-z0-9]{2,8}(?![A-Za-z0-9_-])`. Deduplicate case-insensitively preserving the first token's spelling and first-appearance order.
- `resolve_mentions`: build one alternation of all attached names sorted longest-first, map lowercased name to first index in `names` (`setdefault`), and use a single `re.sub` pass with a boundary-aware case-insensitive pattern; replacement function returns `f"reference image {index} ({canonical_name})"`. Return prompt unchanged when `names` is empty.

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_prompt_mentions.py -v`
Expected: PASS (all tests).

- [ ] **Step 5: Stage changes**

Run:
```powershell
git add src/canvas_copilot/modes/prompt_mentions.py tests/test_prompt_mentions.py
```
Commit only if the owner explicitly authorized committing; suggested message: `feat: add prompt mention parsing and resolution helpers`.

---

### Task 2: Unified prompt composer, auto-insert, and @mention chips

**Files:**
- Modify: `src/canvas_copilot/modes/image_views.py`
- Modify: `tests/test_image_generation.py`

**Interfaces:**
- Consumes: `prompt_mentions.mention_token`, `contains_mention`, `append_mention`, `append_new_mentions` from Task 1.
- Produces: UI with one prompt composer card; callback `_on_reference_upload_change() -> None`; callback `_insert_mention(name: str) -> None`; session key `ig_reference_synced_ids: list[str]`. Existing widget keys `image_gen_prompt`, `image_gen_reference_files`, and `handoff_image` remain.

- [ ] **Step 1: Write failing AppTest tests in `tests/test_image_generation.py`**

Add a `TestImagePromptMentionsUI` class (reuse the `_open_app` pattern from `TestImageGenerationReferencePersistence`: set `EVOLINK_API_KEY`/`APP_PASSWORD`, create `AppTest.from_file(APP_PATH)`, run, `login_app`):

```python
class TestImagePromptMentionsUI:
    APP_PATH = Path(__file__).resolve().parents[1] / "src" / "canvas_copilot" / "app.py"

    def _open_app(self, monkeypatch):
        from streamlit.testing.v1 import AppTest

        monkeypatch.setenv("EVOLINK_API_KEY", "test-key")
        monkeypatch.setenv("APP_PASSWORD", TEST_APP_PASSWORD)
        at = AppTest.from_file(str(self.APP_PATH))
        at.run(timeout=15)
        login_app(at)
        return at

    def test_uploading_reference_auto_inserts_mention_at_end_of_prompt(self, monkeypatch) -> None:
        at = self._open_app(monkeypatch)
        at.text_area(key="image_gen_prompt").set_value("change the character in this image").run(timeout=15)
        at.file_uploader[0].upload("anime_chara.png", PNG_1X1, "image/png").run(timeout=15)
        assert at.text_area(key="image_gen_prompt").value == (
            "change the character in this image @anime_chara.png"
        )

    def test_multiple_uploads_auto_insert_in_upload_order(self, monkeypatch) -> None:
        at = self._open_app(monkeypatch)
        at.text_area(key="image_gen_prompt").set_value("use").run(timeout=15)
        at.file_uploader[0].set_value([
            ("anime_chara.png", PNG_1X1, "image/png"),
            ("character_ref.png", PNG_1X1, "image/png"),
        ]).run(timeout=15)
        assert at.text_area(key="image_gen_prompt").value == (
            "use @anime_chara.png @character_ref.png"
        )

    def test_mention_chip_appends_and_disables_when_present(self, monkeypatch) -> None:
        at = self._open_app(monkeypatch)
        at.file_uploader[0].upload("reference.png", PNG_1X1, "image/png").run(timeout=15)
        at.text_area(key="image_gen_prompt").set_value("a quiet harbor").run(timeout=15)
        chip = next(button for button in at.button if button.label == "@reference.png")
        assert not chip.proto.disabled
        chip.click().run(timeout=15)
        assert at.text_area(key="image_gen_prompt").value == "a quiet harbor @reference.png"
        chip = next(button for button in at.button if button.label == "@reference.png")
        assert chip.proto.disabled

    def test_model_switch_keeps_mentions_without_duplicating(self, monkeypatch) -> None:
        at = self._open_app(monkeypatch)
        at.text_area(key="image_gen_prompt").set_value("Describe").run(timeout=15)
        at.file_uploader[0].upload("reference.png", PNG_1X1, "image/png").run(timeout=15)
        assert at.text_area(key="image_gen_prompt").value == "Describe @reference.png"
        for model_id in ("gemini-nano-banana-2.1", "gpt-image-2.6-sunburst"):
            at.selectbox(key="ig_model_id").set_value(model_id).run(timeout=15)
            assert [file.name for file in at.file_uploader[0].value] == ["reference.png"]
            assert at.text_area(key="image_gen_prompt").value == "Describe @reference.png"

    def test_handoff_image_does_not_auto_insert_but_chip_inserts(self, monkeypatch) -> None:
        at = self._open_app(monkeypatch)
        at.text_area(key="image_gen_prompt").set_value("EDIT PROMPT").run(timeout=15)
        at.session_state["handoff_image"] = {
            "bytes": PNG_1X1, "mime": "image/png", "name": "source.png",
        }
        at.run(timeout=15)
        assert at.text_area(key="image_gen_prompt").value == "EDIT PROMPT"
        chip = next(button for button in at.button if button.label == "@source.png")
        chip.click().run(timeout=15)
        assert at.text_area(key="image_gen_prompt").value == "EDIT PROMPT @source.png"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_image_generation.py::TestImagePromptMentionsUI -v`
Expected: FAIL — prompt does not contain `@filename`, and no `@filename` buttons exist.

- [ ] **Step 3: Implement the composer in `src/canvas_copilot/modes/image_views.py`**

- Import `prompt_mentions as pm`.
- Replace `_render_prompt_card` + `_render_reference_card` with `_render_prompt_composer(spec) -> list`, rendering one `st.container(border=True)`:
  - `ui.section("Prompt", "Describe the image you want. Type @filename to point at a specific reference image.")`.
  - Create `prompt_slot = st.container()` and `reference_slot = st.container()` in that visual order, then populate `reference_slot` first and `prompt_slot` second so uploader/button callbacks update `image_gen_prompt` before the `st.text_area("Prompt", key="image_gen_prompt", ...)` is instantiated.
  - `reference_slot` renders: model-aware caption with `spec.label`, `spec.max_reference_images`, and the Midjourney note when `spec.references_in_prompt`; the existing `st.file_uploader("Reference images", type=["png", "jpg", "jpeg", "webp"], accept_multiple_files=True, key="image_gen_reference_files", help=reference_help, label_visibility="collapsed", on_change=_on_reference_upload_change)`; uploaded preview grid; handoff preview block below a divider.
  - Uploaded previews: keep 3-column grid; for each file show `st.image(file, caption=file.name, width="stretch")` and a `@filename` button (`label=pm.mention_token(file.name)`, unique key per ordered index, `on_click=_insert_mention`, `args=(file.name,)`, `disabled=pm.contains_mention(current_prompt, file.name)`, `width="stretch"`).
  - Handoff block: keep pending-handoff transfer and **Remove attached image** button; add a `@handoff_name` button with key `ig_insert_handoff_mention`, same `_insert_mention` callback and disabled rule.
- Implement callbacks:
  - `_insert_mention(name)`: set `st.session_state["image_gen_prompt"] = pm.append_mention(st.session_state.get("image_gen_prompt", ""), name)`.
  - `_on_reference_upload_change()`: read `files = st.session_state.get("image_gen_reference_files") or []`; `previous_ids = set(st.session_state.get("ig_reference_synced_ids", []))`; `new_names = [file.name for file in files if file.file_id not in previous_ids]`; if `new_names`, set `image_gen_prompt = pm.append_new_mentions(st.session_state.get("image_gen_prompt", ""), new_names)`; store `ig_reference_synced_ids = [file.file_id for file in files]`.
- Update `render_mode` to call `_render_prompt_composer(spec_for_refs)` in the left column; keep right settings and `_generate` call unchanged in this task.
- Keep model-switch upload persistence: uploader `key`, `type`, `accept_multiple_files`, `max_upload_size` stay constant across models.

- [ ] **Step 4: Run new and existing image UI tests**

Run: `uv run pytest tests/test_image_generation.py -v`
Expected: PASS — new `TestImagePromptMentionsUI` tests plus existing model-menu, reference-persistence, and generate-flow tests pass.

- [ ] **Step 5: Stage changes**

Run:
```powershell
git add src/canvas_copilot/modes/image_views.py tests/test_image_generation.py
```
Commit only if authorized; suggested message: `feat: add unified image prompt composer with @mention insertion`.

---

### Task 3: Mention validation, resolution before generation, docs

**Files:**
- Modify: `src/canvas_copilot/modes/image_views.py`
- Modify: `tests/test_image_generation.py`
- Modify: `README.md`

**Interfaces:**
- Consumes: `prompt_mentions.missing_mentions`, `prompt_mentions.resolve_mentions` from Task 1; existing `ig.collect_input_records`, `ig.validate_reference_count`, `ig.generate_images`; composer from Task 2.
- Produces: `_generate` blocks unmatched mentions and passes resolved prompt to `generate_images`; `st.session_state["last_prompt"]` stores resolved prompt.

- [ ] **Step 1: Write failing AppTest tests in `tests/test_image_generation.py`**

Add `TestImagePromptMentionGeneration` using an `_open_app` helper and a fake Evolink setup that records `uploads` (`upload_image` calls: `name`, `mime`, `bytes`) and `payloads` (`create_generation_task` payloads), patches `poll_task` to return a completed task with one result URL, patches `download_image` to `PNG_1X1`, and patches `providers.build_context` to `ProviderContext(api_key="test-key", client=SimpleNamespace())` (same pattern as `TestEvolinkGenerateFlow._run_generate`).

Include these tests:

```python
def test_unmatched_mention_blocks_generation_with_warning(self, monkeypatch) -> None:
    at = self._open_app(monkeypatch)
    uploads, payloads = self._install_fake_generation(monkeypatch)
    at.text_area(key="image_gen_prompt").set_value("use @ghost.png").run(timeout=15)
    next(button for button in at.button if button.label == "Generate").click().run(timeout=15)
    assert any("@ghost.png" in warning.value for warning in at.warning)
    assert uploads == [] and payloads == []
    assert "last_images" not in at.session_state

def test_removing_upload_blocks_leftover_mention(self, monkeypatch) -> None:
    at = self._open_app(monkeypatch)
    uploads, payloads = self._install_fake_generation(monkeypatch)
    at.file_uploader[0].upload("reference.png", PNG_1X1, "image/png").run(timeout=15)
    at.file_uploader[0].clear().run(timeout=15)
    next(button for button in at.button if button.label == "Generate").click().run(timeout=15)
    assert any("@reference.png" in warning.value for warning in at.warning)
    assert uploads == [] and payloads == []

def test_resolved_prompt_is_sent_and_stored_after_model_switch(self, monkeypatch) -> None:
    at = self._open_app(monkeypatch)
    uploads, payloads = self._install_fake_generation(monkeypatch)
    at.file_uploader[0].set_value([
        ("anime_chara.png", PNG_1X1, "image/png"),
        ("character_ref.png", PNG_1X1, "image/png"),
    ]).run(timeout=15)
    at.text_area(key="image_gen_prompt").set_value(
        "change @anime_chara.png using @character_ref.png and keep @anime_chara.png"
    ).run(timeout=15)
    at.selectbox(key="ig_model_id").set_value("gemini-nano-banana-2.1").run(timeout=15)
    next(button for button in at.button if button.label == "Generate").click().run(timeout=15)
    assert [upload["name"] for upload in uploads] == ["anime_chara.png", "character_ref.png"]
    assert payloads[0]["prompt"] == (
        "change reference image 1 (anime_chara.png) using reference image 2 (character_ref.png) "
        "and keep reference image 1 (anime_chara.png)"
    )
    assert payloads[0]["image_urls"] == [
        "https://files.evolink.ai/anime_chara.png",
        "https://files.evolink.ai/character_ref.png",
    ]
    assert at.session_state["last_prompt"] == payloads[0]["prompt"]

def test_handoff_is_reference_one_before_uploads(self, monkeypatch) -> None:
    at = self._open_app(monkeypatch)
    uploads, payloads = self._install_fake_generation(monkeypatch)
    at.session_state["handoff_image"] = {
        "bytes": PNG_1X1, "mime": "image/png", "name": "source.png",
    }
    at.run(timeout=15)
    at.file_uploader[0].upload("ref.png", PNG_1X1, "image/png").run(timeout=15)
    at.text_area(key="image_gen_prompt").set_value(
        "compare @source.png with @ref.png"
    ).run(timeout=15)
    next(button for button in at.button if button.label == "Generate").click().run(timeout=15)
    assert [upload["name"] for upload in uploads] == ["source.png", "ref.png"]
    assert payloads[0]["prompt"] == (
        "compare reference image 1 (source.png) with reference image 2 (ref.png)"
    )
    assert payloads[0]["image_urls"] == [
        "https://files.evolink.ai/source.png",
        "https://files.evolink.ai/ref.png",
    ]

def test_midjourney_budget_uses_resolved_prompt(self, monkeypatch) -> None:
    at = self._open_app(monkeypatch)
    uploads, payloads = self._install_fake_generation(monkeypatch)
    at.file_uploader[0].upload("ref.png", PNG_1X1, "image/png").run(timeout=15)
    at.text_area(key="image_gen_prompt").set_value(" ".join(["@ref.png"] * 100)).run(timeout=15)
    at.selectbox(key="ig_model_id").set_value("mj-v8.2").run(timeout=15)
    next(button for button in at.button if button.label == "Generate").click().run(timeout=15)
    assert any("2048" in error.value for error in at.error)
    assert payloads == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_image_generation.py::TestImagePromptMentionGeneration -v`
Expected: FAIL — unmatched mentions are not blocked, prompt is sent with literal `@filename`, `last_prompt` still has raw prompt, and the Midjourney prompt stays short enough to pass.

- [ ] **Step 3: Implement validation/resolution in `_generate` (`src/canvas_copilot/modes/image_views.py`)**

After `too_many = ig.validate_reference_count(spec, len(input_records))` and its warning return:

```python
names = [record["name"] for record in input_records]
missing = pm.missing_mentions(cleaned_prompt, names)
if missing:
    st.warning(
        f"Prompt references {', '.join(missing)} but no attached reference image matches. "
        "Attach the matching image or remove the mention before generating."
    )
    return

resolved_prompt = pm.resolve_mentions(cleaned_prompt, names)
```

Pass `resolved_prompt` (not `cleaned_prompt`) to `ig.generate_images(...)`, and store `st.session_state["last_prompt"] = resolved_prompt`. Keep `cleaned_prompt` for the empty-prompt check only.

- [ ] **Step 4: Update Image Generation docs in `README.md`**

Add a bullet under **Image Generation mode** describing the unified prompt/reference composer: drag/drop reference images into the prompt card, `@filename` mention tokens inserted automatically or via each reference's chip, mentions resolved to `reference image N (filename)` in Evolink order (handoff first), unmatched mentions blocking Generate with a warning, and references/prompt surviving model switches.

- [ ] **Step 5: Run new tests and the full offline suite**

Run: `uv run pytest tests/test_image_generation.py::TestImagePromptMentionGeneration -v`
Expected: PASS.

Run: `uv run pytest -m "not integration" -q`
Expected: all tests pass (no failures; live integration test deselected).

- [ ] **Step 6: Stage changes**

Run:
```powershell
git add src/canvas_copilot/modes/image_views.py tests/test_image_generation.py README.md
```
Commit only if authorized; suggested message: `feat: resolve image prompt mentions and validate references`.

---

## Self-Review Notes

- Spec coverage: unified composer and captions (Task 2), auto-insert + chips + handoff no-auto-insert + model-switch persistence (Task 2), mention helpers and all syntax/resolution/edge rules (Task 1), validation + resolved payload + `last_prompt` + handoff order + Midjourney budget + README (Task 3), full offline suite (Task 3).
- Type/signature consistency: Task 1 exports exactly the six functions used in Tasks 2–3; `_on_reference_upload_change`/`_insert_mention` names used consistently; session key `ig_reference_synced_ids` consistent.
- No new dependencies, no JavaScript components, `generate_images` API unchanged.
