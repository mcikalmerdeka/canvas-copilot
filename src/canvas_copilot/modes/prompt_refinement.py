"""Prompt refinement pipeline — chat-driven rewrites of a finished prompt.

Refinement never applies diffs. Every request returns a complete replacement in
the same format as the current prompt, so the current prompt always carries the
full applied state. That is also why only the recent user requests travel as
history: resending every earlier prompt would double the payload for no gain.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Sequence

from canvas_copilot.modes import prompt_generation as pg
from canvas_copilot.modes.prompt_formats import EDIT_EXEMPLAR, get_format

logger = logging.getLogger(__name__)

PIPELINE_REFINE = "refine"
REFINEMENT_HISTORY_LIMIT = 12
EDIT_FORMAT_ID = "edit"

REFINE_SYSTEM_PROMPT_TEMPLATE = """You are an expert prompt editor for text-to-image generation models.

The user has an existing finished prompt. Apply the new refinement request and return ONE complete revised prompt.

Rules:
- Return the revision in the same format as the current prompt, following the exemplar below exactly: same sections, labels, field names, order, tone, and level of detail.
- Change only what the new refinement request asks for. Preserve every detail the request does not implicate.
- If the request conflicts with an existing detail, the request wins, but make the smallest coherent change that satisfies it.
- Never replace the prompt with a different subject or scene.
- Depict only clearly adult subjects; never render minors.
- Output only the complete revised prompt — no preamble, no commentary, no code fences.
- {output_rule}

=== EXEMPLAR FORMAT ({format_id}) ===
{exemplar}
=== END EXEMPLAR ==="""

REFINE_EDIT_SYSTEM_PROMPT_TEMPLATE = """You are an expert prompt editor for image-EDITING prompts (image-to-image editing, inpainting, and outpainting).

The current prompt describes an edit of the attached source image. Apply the new refinement request and return ONE complete revised image-editing prompt.

Rules:
- Keep the current prompt's edit structure, tone, and level of detail, following the exemplars below.
- Change only what the new refinement request asks for. Preserve every requirement, preservation clause, and negative constraint the request does not implicate.
- Use the attached source image as context so the revision stays grounded in its real content; do not invent changes beyond the request.
- Never invent changes beyond the refinement request; when it is ambiguous, choose the most conservative interpretation that satisfies it.
- Depict only clearly adult subjects; never render minors.
- Output only the complete revised prompt — no preamble, no commentary, no code fences.

=== EDIT EXEMPLARS ===
{exemplar}
=== END EDIT EXEMPLARS ==="""

REFINE_USER_TEMPLATE = """CURRENT PROMPT:
\"\"\"
{current_prompt}
\"\"\"
{history_block}
NEW REFINEMENT REQUEST:
\"\"\"
{request}
\"\"\"

Apply the new request to the current prompt and return ONE complete revised prompt in the same format. Output only the prompt."""


def recent_requests(history: Sequence[str]) -> list[str]:
    """Return the most recent non-empty refinement requests, oldest first."""
    cleaned = [item.strip() for item in history if item and item.strip()]
    return cleaned[-REFINEMENT_HISTORY_LIMIT:]


def _history_block(history: Sequence[str]) -> str:
    requests = recent_requests(history)
    if not requests:
        return ""
    lines = "\n".join(
        f"{index}. {request}" for index, request in enumerate(requests, start=1)
    )
    return f"\nEARLIER REFINEMENT REQUESTS (oldest first):\n{lines}\n"


def build_refine_system_prompt(result_format: str) -> str:
    """Assemble the refinement system prompt for a result's stored format."""
    if result_format == EDIT_FORMAT_ID:
        return REFINE_EDIT_SYSTEM_PROMPT_TEMPLATE.format(exemplar=EDIT_EXEMPLAR)
    fmt = get_format(result_format)
    output_rule = pg.JSON_OUTPUT_RULE if fmt["is_json"] else pg.TEXT_OUTPUT_RULE
    return REFINE_SYSTEM_PROMPT_TEMPLATE.format(
        format_id=result_format,
        exemplar=fmt["exemplar_text"],
        output_rule=output_rule,
    )


def build_refine_user_content(
    current_prompt: str,
    request: str,
    history: Sequence[str] = (),
    image_url: str | None = None,
) -> str | list[dict]:
    """Build the refinement user message, with an optional source image part."""
    text = REFINE_USER_TEMPLATE.format(
        current_prompt=current_prompt.strip(),
        history_block=_history_block(history),
        request=request.strip(),
    )
    if image_url:
        return [
            {"type": "input_text", "text": text},
            {"type": "input_image", "image_url": image_url},
        ]
    return text


def generate_refined_prompt(
    client,
    result_format: str,
    current_prompt: str,
    request: str,
    history: Sequence[str] = (),
    image_url: str | None = None,
) -> str:
    """One blocking refinement call; returns the complete revised prompt.

    Raises ValueError for blank inputs and invalid format-3 JSON, and
    RuntimeError for an empty model response. Callers must keep the previous
    prompt when either happens.
    """
    if not current_prompt.strip():
        raise ValueError("A current prompt is required before refining.")
    if not request.strip():
        raise ValueError("A refinement request is required.")

    system_prompt = build_refine_system_prompt(result_format)
    user_content = build_refine_user_content(current_prompt, request, history, image_url)
    logger.info(
        "Prompt refinement started (format=%s, history=%d, image=%s)",
        result_format,
        len(recent_requests(history)),
        bool(image_url),
    )
    start_time = time.perf_counter()
    revised = pg.call_model(client, system_prompt, user_content)
    if not revised.strip():
        raise RuntimeError("The model returned an empty revised prompt.")
    if result_format == "format_3" and pg.try_parse_json(revised) is None:
        raise ValueError("The model returned invalid JSON; the revision was not applied.")
    logger.info(
        "Prompt refinement finished: %d characters in %.1fs",
        len(revised),
        time.perf_counter() - start_time,
    )
    return revised
