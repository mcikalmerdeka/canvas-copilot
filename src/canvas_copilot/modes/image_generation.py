"""Image Generation mode — text-to-image through Evolink's model catalog.

The chosen `model_registry.EvolinkModel` drives the request: reference images
are uploaded as public URLs, the task is created on Evolink's async API, polled
with live progress, and its result images are downloaded. Each model's option
menus, limits, and payload shape come from its registry spec.
"""

from __future__ import annotations

import logging

from canvas_copilot.core import evolink_api as ev
from canvas_copilot.core import model_registry as mr

logger = logging.getLogger(__name__)

# Default format menu for models that support output formats without declaring
# a narrower list (the GPT Image models).
FORMAT_OPTIONS = {
    "png": "PNG",
    "jpeg": "JPEG",
    "webp": "WEBP",
}
FORMAT_MIME = {
    "png": "image/png",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
}

# Midjourney's API route has no size parameter: the aspect ratio is written
# into the prompt as --ar (see model_registry.ASPECT_RATIOS_MJ).
MJ_ASPECT_OPTIONS = tuple([("auto", "Auto"), *[(ratio, ratio) for ratio in mr.ASPECT_RATIOS_MJ]])


def collect_input_records(reference_files, handoff_image: dict | None) -> list[dict]:
    """Merge the handoff image (from Prompt Generation) and uploaded references
    into one ordered list of `{bytes, mime, name}` input records."""
    records: list[dict] = []
    if handoff_image:
        records.append({
            "bytes": handoff_image["bytes"],
            "mime": handoff_image["mime"],
            "name": handoff_image["name"],
        })
    for file in reference_files or []:
        records.append({
            "bytes": file.getvalue(),
            "mime": file.type or "image/png",
            "name": file.name,
        })
    return records


def validate_reference_count(spec, count: int) -> str | None:
    """None when the reference count fits the model, else a warning message."""
    cap = spec.max_reference_images
    if count > cap:
        return f"{spec.label} accepts up to {cap} reference image(s) — remove {count - cap}."
    return None


def generate_images(
    api_key: str,
    spec,
    prompt: str,
    input_records: list[dict],
    *,
    size: str | None = None,
    quality: str | None = None,
    resolution: str | None = None,
    n: int | None = None,
    output_format: str | None = None,
    model_params: dict | None = None,
    negative_prompt: str | None = None,
    on_progress=None,
) -> list[bytes]:
    """One Evolink image task end-to-end: upload refs → create → poll → download.

    `spec` (a model_registry.EvolinkModel) drives the payload shape: params the
    model doesn't support are omitted, Midjourney's references travel inside
    the prompt and its aspect ratio becomes an --ar flag.

    Returns the finished image bytes in the order the server returned them.
    Raises RuntimeError with the server's reason when the task fails or comes
    back empty.
    """
    reference_urls: list[str] = []
    if input_records and spec.max_reference_images > 0:
        for reference_index, record in enumerate(input_records, start=1):
            reference_urls.append(
                ev.upload_image(api_key, record["bytes"], record["mime"], record["name"])
            )
            logger.info(
                "Reference image uploaded (%d/%d): %s",
                reference_index,
                len(input_records),
                record["name"],
            )

    model_prompt = mr.build_model_prompt(spec, prompt, reference_urls)
    if spec.aspect_via_prompt:
        aspect_flag = mr.aspect_prompt_flag(size)
        if aspect_flag:
            model_prompt = f"{model_prompt} {aspect_flag}".strip()
        payload_size = None
    else:
        payload_size = size

    if spec.aspect_via_prompt and len(model_prompt) > 2048:
        raise RuntimeError(
            f"Midjourney prompts are limited to 2048 characters (got {len(model_prompt)}). "
            "Shorten the prompt or remove reference images."
        )

    payload = ev.build_generation_payload(
        spec.model_id,
        model_prompt,
        size=payload_size,
        quality=quality,
        n=n,
        output_format=output_format if spec.supports_output_format else None,
        # Midjourney receives references inside the prompt — no image_urls key.
        image_urls=None if spec.references_in_prompt else (reference_urls or None),
        resolution=resolution,
        model_params=model_params,
        negative_prompt=negative_prompt,
    )
    task = ev.create_generation_task(api_key, payload)
    logger.info("Generation task created: %s", task["id"])
    final_task = ev.poll_task(
        lambda task_id: ev.fetch_task(api_key, task_id),
        task["id"],
        on_progress=on_progress,
    )
    if final_task["status"] != ev.STATUS_COMPLETED:
        raise RuntimeError(ev.describe_failure(final_task))
    urls = ev.extract_result_urls(final_task)
    if not urls:
        raise RuntimeError("Evolink marked the task completed but returned no images.")
    logger.info("Task completed: %d image(s) ready to download", len(urls))
    return [ev.download_image(url) for url in urls]


def render(ctx) -> None:
    """Render the Image Generation workspace (UI lives in image_views)."""
    from canvas_copilot.modes import image_views

    image_views.render_mode(ctx)
