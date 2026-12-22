![Canvas Copilot — Prompt. Generate. Refine.](assets/header.png)

# 🎨 Canvas Copilot

A Streamlit app with two modes, running entirely on **Evolink** (EvoLink.AI):

- **Image Generation** — turn prompts into images with a catalog of image models, with reference images, aspect ratios, and per-model quality controls.
- **Prompt Generation** — build a prompt from curated facets, upgrade a rough idea, reverse-engineer a prompt from an uploaded photo, or turn an edit request into a structured image-editing prompt, using `gpt-6-luna` through Evolink's OpenAI-compatible gateway. Any finished prompt can then be refined in a chat workspace.

## Provider

Evolink is the single backend:

| | Evolink |
|---|---|
| API key (in `.env`) | `EVOLINK_API_KEY` |
| Image models | GPT Image 2.6 / 2.5 (both variants of each), Nano Banana 2.1 / 3, Grok Imagine 2.0, Midjourney v8.2, Qwen Image 3.0 / Pro, Seedream 5.5, MiniMax H3 Image |
| Prompt Generation | OpenAI-compatible Responses API at `direct.evolink.ai` (`gpt-6-luna`, same parameters as the OpenAI API) |
| Image flow | Async task API (`/v1/images/generations` → poll `/v1/tasks/{id}` with a live progress bar); reference images uploaded to Evolink's file service and passed as URLs; finished images downloaded from task result URLs (valid 24 h; Midjourney 30 days) |
| Quality tiers | Per model: token tiers (GPT Image), resolution tiers 1K–4K (Nano Banana 2.1 / Qwen), 1K–8K (Nano Banana 3), 1K/1.5K/2K (Seedream), standard/HD (Midjourney); GPT Image 2.6 and MiniMax H3 Image add separate 1K/2K/4K resolution params, Grok a 1K/2K one |

Only `EVOLINK_API_KEY` is needed; the app stops with a clear message when it is missing. Prompt Generation's image capabilities first upload the picture through `files-api.evolink.ai` (files expire after 72 h) because the Responses API needs a downloadable URL rather than inline base64.

## Features

### Image Generation mode

- Text prompt → image with a model catalog in the Model dropdown — GPT Image 2.6 / 2.5 (both variants of each), **Nano Banana 2.1 / 3**, **Grok Imagine 2.0**, **Midjourney v8.2**, **Qwen Image 3.0 / 3.0 Pro**, **Seedream 5.5**, and **MiniMax H3 Image** — with option menus that adapt per model (the registry in `src/canvas_copilot/core/model_registry.py` is transcribed from each model's official API spec).
- Optional **reference images** in a unified prompt composer: drag/drop files into the prompt card, and reference them inline as `@filename`. Dropping new files auto-inserts their `@filename` token at the prompt cursor (replacing any selected text), and each attached reference has an `@filename` chip to insert it at the cursor later. Removing a reference automatically removes its `@filename` mention(s) from the prompt. Before sending, mentions resolve to `reference image N (filename)` in Evolink's upload order (handoff image first, then uploads); unmatched mentions block Generate with a warning. Uploaded references and prompt text survive model switches. References are uploaded to Evolink's file service and passed as URLs (most models), or folded into the prompt text (Midjourney).
- Controls for **size/aspect ratio**, **quality** (token tiers for GPT Image / Grok; 1K/1.5K/2K for Seedream; resolution tiers 1K–4K for Nano Banana 2.1 and Qwen, 1K–8K for Nano Banana 3; standard/HD for Midjourney; none for MiniMax H3 Image), **variations**, **output format**, a **resolution** tier for GPT Image 2.6, MiniMax H3 Image, and Grok, a **speed** mode (Fast/Draft) for Midjourney, and a **negative prompt** for Qwen.
- Multiple variations render in a tiled grid, each with its own download button.

### Prompt Generation mode

Powered by `gpt-6-luna` with **medium reasoning effort**, called through Evolink's **Responses API** (text and image input, ~1M context window). The selected format's exemplar file is injected directly into the model context as the template to emulate.

Four capabilities, selectable in the workspace, plus a post-generation refinement stage:

1. **Prompt Builder** (default) — choose a subject type and fill curated facets: character (age, gender presentation, hair, outfit, pose, expression), scene (setting, time of day, lighting, atmosphere, props), camera (framing, angle, lens, depth of field, composition), style (medium, palette, mood), and finishing touches (extra notes, negative constraints). A **Starting prompt** box accepts a prompt you already have and lets the facets enrich it rather than replace it. A persistent section selector keeps the active facet group open while you choose multiple options, and a live **Brief preview** shows the exact structured brief the model receives. **Start from a preset**, **Surprise me**, and **Reset** speed up iteration. Presets cover editorial portrait, candid street, golden-hour lifestyle, studio product, moody cinematic, travel landscape, and illustration. The model rewrites the brief into the selected format, so the three exemplar structures below remain the final output contract.
2. **Upgrade Prompt** — paste a rough prompt; the model expands it into the selected format.
3. **Image-to-Prompt** — upload one image (PNG/JPEG/WEBP); the model studies it and writes the prompt that would recreate a photo like it. An optional "extra direction" field steers attention (e.g. *focus on the lighting*).
4. **Image-Edit Prompt** — upload the image you want to edit plus a rough edit request (*"remove the text and QR code, keep everything else identical"*, *"extend downward, keep the new city to the bottom 15%"*); the model turns it into a richly structured **image-editing prompt** (task framing, element-by-element changes, restoration/construction guidance, strict preservation requirements, negative constraints, output spec). This capability uses its own dedicated exemplars in `prompts/edit_prompt.md` instead of the three generation formats, and the model studies the uploaded image so the prompt references its real content (named subjects, palette, composition).
5. **Refine Prompt** — after any capability produces a prompt, the result card's **Refine prompt** action opens a chat workspace. The generated prompt becomes version 1; each message (*"make the lighting warmer, keep the pose"*, *"remove the second person"*) returns a complete revised prompt in the same format and appends a version labelled by that request. Version history supports non-destructive restore, the output format is locked while refining, and Download / Use in Image Generation always act on the latest revision. Edit prompts keep their source image attached as refinement context. Builder and legacy text inputs are restored when you return; the uploader field is cleared, while the result's source image stays attached.

Three target prompt formats (one at a time), each backed by a real exemplar in `prompts/`:

| Format | Style | Exemplar |
|---|---|---|
| Format 1 | Narrative prose ending with negative restrictions | `prompts/format_1.md` |
| Format 2 | Labeled sections (`Direction:`, `Mood:`, `Camera:`, …) | `prompts/format_2.md` |
| Format 3 | Structured JSON object | `prompts/format_3.json` |

Results render in **Rendered / Raw (copy-ready)** tabs — format 3 renders as a JSON tree, with a fallback to raw output if the model ever returns invalid JSON — plus a download button (`.md` or `.json` per format; edit prompts download as `prompt_edit.md`) and a **Use in Image Generation** button that switches modes and pre-fills the Image Generation prompt box. A **Refine prompt** button opens the chat workspace described above; the latest revision flows through Download and Use in Image Generation, and returning restores the builder and legacy text inputs (the uploader field is cleared, but the result keeps its source image). Builder results also expose the exact brief used in a collapsible panel. For the two image capabilities, the uploaded image is carried along too: Image Generation shows it as an attached reference (removable with one click) and uploads it alongside your new prompt, so the edit loop is upload → describe → generate without re-attaching. Inputs and the last result survive Streamlit reruns.

## Getting started

Requirements: **Python 3.14+** and [uv](https://docs.astral.sh/uv/).

1. Install dependencies:

   ```pwsh
   uv sync
   ```

2. Create a `.env` file in the project root with your Evolink key and a personal app password:

   ```dotenv
   EVOLINK_API_KEY=...
   APP_PASSWORD=...
   ```

3. Run the app:

   ```pwsh
   uv run streamlit run streamlit_app.py
   ```

   Enter `APP_PASSWORD` on the unlock screen.

## Deploy to Streamlit Community Cloud

The app URL can stay **public**; access is protected by a single-user password gate with no rate limiting:

- **In-app password gate** — `src/canvas_copilot/auth.py` renders only the unlock screen until `APP_PASSWORD` is entered. It **fails closed** when `APP_PASSWORD` is missing (shows a configuration error and stops) so a forgotten secret can never leave the app open.
- **Server-side secrets** — `EVOLINK_API_KEY` and `APP_PASSWORD` live in Streamlit Cloud's **Secrets** setting, read through `st.secrets`. The API key never reaches the browser, and anonymous visitors cannot trigger any API call because the app UI is not rendered before login.
- **Same variables locally and on Cloud** — local `.env` (gitignored) and Streamlit Cloud Secrets hold the same two values, just in their respective syntaxes:

  ```dotenv
  # .env (local only, never committed)
  EVOLINK_API_KEY=your-evolink-api-key
  APP_PASSWORD=a-long-random-passphrase
  ```

  ```toml
  # Streamlit Cloud → App settings → Secrets
  EVOLINK_API_KEY = "your-evolink-api-key"
  APP_PASSWORD = "a-long-random-passphrase"
  ```

  Locally, `st.secrets` is checked first and the environment (loaded from `.env`) is the fallback; on Cloud, `st.secrets` supplies both values.

> [!IMPORTANT]
> **The GitHub repository is currently public.** The four runtime prompt exemplars in `src/canvas_copilot/prompts/` (`format_1.md`, `format_2.md`, `format_3.json`, `edit_prompt.md`) are loaded at import time and were previously gitignored, which would crash a fresh cloud clone. They are now tracked. If you push to the public repository, those exemplar files become public too. If you want to keep them private, make the GitHub repository private before pushing (the app itself can still be made public in its Sharing settings) or move the exemplars out of the public repo.

### 1. Push the code

Commit and push the repository, including `streamlit_app.py`, `src/canvas_copilot/app.py`, `src/canvas_copilot/auth.py`, and the tracked files in `src/canvas_copilot/prompts/`. Never commit `.env` or `.streamlit/secrets.toml` (both are gitignored).

### 2. Create the app

1. Go to [share.streamlit.io](https://share.streamlit.io) → **Create app** → **Yup, I have an app**.
2. Fill in: Repository `mcikalmerdeka/canvas-copilot`, Branch `main`, Main file path `streamlit_app.py`.
3. Open **Advanced settings**:
   - **Python version**: select `3.14` (matches `.python-version` and `pyproject.toml`).
   - **Secrets**: paste both values using the same `APP_PASSWORD` as your local `.env`:

     ```toml
     EVOLINK_API_KEY = "your-evolink-api-key"
     APP_PASSWORD = "a-long-random-passphrase"
     ```

4. Click **Deploy**. Streamlit Cloud detects `uv.lock` and installs dependencies with `uv`.

### 3. Use it

- Open the public app URL, enter `APP_PASSWORD`, and use it normally. No rate limiting is applied because there is only one legitimate user.
- Keep the app's **Settings → Sharing** public if you want the URL to stay public; the password gate protects it. Optionally, switching the app to "Only specific people can view this app" adds Cloud-level sign-in on top.
- To rotate either secret, update the value in **App settings → Secrets** (and your local `.env`); no code change is needed.
- Use a long random passphrase for `APP_PASSWORD` since the app URL is public and there is no rate limiting on the unlock form.

## Testing

The test suite covers the provider configuration, Evolink payload/poll logic, package imports, the format registry, LLM message building, output handling (code-fence stripping, JSON parsing), prompt-builder catalog/brief composition, refinement prompt construction and version rollback, AppTest interaction flows, and bare-mode rendering of both modes:

```pwsh
uv run pytest                # full offline suite + 1 live test
uv run pytest -m integration # live test: one real gpt-6-luna call (needs EVOLINK_API_KEY)
uv run pytest -m "not integration"  # offline only (default behavior: live test auto-skips without a key)
```

`tests/test_imports.py` is the package-wide import smoke test: it fails loudly if any module stops importing cleanly after a move or rename. `tests/test_prompt_builder_ui.py` drives the real app through Streamlit's `AppTest` with a fake model call, covering presets, facet visibility, validation, the brief payload, and the Image Generation handoff. `tests/test_prompt_refinement.py` pins the refinement payloads and JSON rejection, while `tests/test_prompt_refine_ui.py` covers entry, revisions, failure rollback, applied-history semantics, version restore, form-state restoration, image-URL caching, the real Image-Edit path, and the latest-revision handoff.

## Interface

The app uses a warm-paper light theme with a matching dark variant, Fraunces headings, IBM Plex Sans body text, teal accents, 10px radii, and bordered cards. The header shows the Evolink badge and the active mode; a missing key is reported in the main area. There is no provider selector — Evolink is the only backend. Prompt Generation uses a two-column builder (facets on the left, live brief and Generate on the right) and renders results in a full-width card. Refine Prompt uses a two-column chat workspace (transcript on the left, current prompt, version history, and actions on the right). Image Generation uses a two-column workspace (prompt and references on the left, output settings and Generate on the right) with a responsive result grid. Theme tokens live in `.streamlit/config.toml`; shared presentation helpers live in `src/canvas_copilot/ui.py`.

## Project layout

```
streamlit_app.py            Root entry point (Streamlit Cloud runs this; adds src/ to sys.path)
src/canvas_copilot/
  app.py                    App script: password gate, header, mode switch, dispatch
  auth.py                   Single-user password gate (APP_PASSWORD, fail-closed)
  ui.py                     Shared presentation helpers (headers, badges, sections, empty states)
  settings/providers.py     Evolink configuration: st.secrets/env key, Responses-API client, ProviderContext
  core/evolink_api.py       Evolink image-task API client (upload refs, create/poll tasks, download)
  core/model_registry.py    Per-model specs for the Evolink image catalog (option menus, limits, payload shape)
  modes/image_generation.py Image Generation request logic (Evolink model catalog)
  modes/image_views.py      Image Generation workspace (prompt, references, settings, results)
  modes/prompt_catalog.py   Builder facets, option prose, presets, brief composition
  modes/prompt_generation.py Prompt Generation pipeline (gpt-6-luna via Evolink's Responses API)
  modes/prompt_views.py     Prompt Generation workspace (builder, legacy capabilities, result card)
  modes/prompt_refinement.py Refinement pipeline (chat instruction → complete revised prompt)
  modes/prompt_refine_view.py Refinement chat workspace (versions, restore, download, handoff)
  modes/prompt_formats.py   Registry of the three prompt formats + the edit exemplar loader
  prompts/                  Exemplar files injected as prompt templates (required at runtime; tracked)
tests/                      Pytest suite (imports, pipelines, catalog, AppTest, one live-API test)
.streamlit/config.toml      Theme tokens (fonts, colors, radii)
assets/header.png           README header banner
```

## Notes

- **Aspect ratios are set in the UI, not the prompt**, for image generation — describe composition instead of writing "16:9" into the text (the Midjourney model is the one exception: its route has no size parameter, so the chosen ratio is appended as `--ar` on your behalf).
- Prompt Generation always depicts clearly adult subjects; the system prompt enforces this in every capability, and every builder character option describes an adult.
- Adding a builder facet or option is one entry in `modes/prompt_catalog.py`; the builder UI, brief renderer, preset validation, and randomizer follow automatically.
- Adding a fourth prompt format is one registry entry in `prompt_formats.py` plus its exemplar file in `prompts/`.
- Adding an Evolink image model is one `EvolinkModel` entry in `core/model_registry.py` (transcribed from its API spec page) — the UI menus, validation, and payload shape follow automatically.
