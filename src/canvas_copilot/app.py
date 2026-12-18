"""Canvas Copilot — a single-provider Streamlit app with two modes.

- Image Generation: text-to-image through Evolink's model catalog
  (modes/image_generation.py).
- Prompt Generation: guided prompt building, raw-prompt upgrades, or prompt
  reverse-engineering from images with `gpt-6-luna` (modes/prompt_generation.py).

Both modes run through Evolink (settings/providers.py): image work on its async
task API, text work on its OpenAI-compatible Responses API (`EVOLINK_API_KEY`).
"""

import logging

import streamlit as st
from dotenv import load_dotenv

from canvas_copilot import auth, ui
from canvas_copilot.modes import image_generation, prompt_generation
from canvas_copilot.settings import providers

MODES = ("Image Generation", "Prompt Generation")

# Terminal progress logging for generation milestones (source image uploads,
# task progress, prompt/image finished, failures). Root stays at WARNING so
# third-party chatter (openai/httpx DEBUG|INFO) doesn't flood the console;
# only this package's loggers emit at INFO.
logging.basicConfig(
    level=logging.WARNING,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
    datefmt="%H:%M:%S",
)
logging.getLogger("canvas_copilot").setLevel(logging.INFO)

load_dotenv()

st.set_page_config(
    page_title="Canvas Copilot",
    page_icon=":material/palette:",
    layout="wide",
)


def _run_app() -> None:
    # --- Mode switch ----------------------------------------------------------------

    # A handoff (e.g. "Use in Image Generation") stages the new mode here, because
    # the segmented control has already been instantiated by the time the button
    # inside a mode is clicked.
    pending_mode = st.session_state.pop("pending_mode", None)
    if pending_mode in MODES:
        st.session_state["app_mode"] = pending_mode

    preview_mode = st.session_state.get("app_mode", MODES[0])
    if preview_mode not in MODES:
        preview_mode = MODES[0]
    if "app_mode" not in st.session_state:
        st.session_state["app_mode"] = preview_mode

    ui.page_header(
        "Canvas Copilot",
        (
            "Build a richly structured prompt, inspect it, then hand it straight to "
            "the image workspace."
            if preview_mode == "Prompt Generation"
            else "Describe anything. Attach references when you want control. Paint it."
        ),
        badges=(
            (providers.PROVIDER_LABEL, ":material/cloud:", "blue"),
            (
                "gpt-6-luna" if preview_mode == "Prompt Generation" else "GPT Image",
                ":material/model_training:",
                "violet",
            ),
            (preview_mode, ":material/tune:", "gray"),
        ),
    )

    mode = st.segmented_control(
        "Mode",
        MODES,
        key="app_mode",
        required=True,
        label_visibility="collapsed",
        help="Pick what Canvas Copilot should help you do.",
    )

    # --- Provider context -----------------------------------------------------------

    api_key = providers.get_api_key()
    if not api_key:
        st.error(providers.missing_key_message())
        # st.stop() halts a real session right here; in bare-mode imports it is a
        # no-op, so the context stays unset and dispatch below is skipped.
        st.stop()
        ctx = None
    else:
        ctx = providers.build_context(api_key)

    # --- Dispatch -------------------------------------------------------------------

    if ctx:
        if mode == "Prompt Generation":
            prompt_generation.render(ctx)
        else:
            image_generation.render(ctx)


# The password gate runs before any app state or API client exists. It fails
# closed when APP_PASSWORD is absent, so a public deployment can never fall
# through to the app by accident.
if not auth.require_authentication():
    st.stop()
else:
    _run_app()
