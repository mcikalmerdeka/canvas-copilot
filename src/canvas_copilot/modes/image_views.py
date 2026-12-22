"""Image Generation UI.

Model menus and request shaping live in `image_generation.py` / the model
registry; this module lays out the prompt, references, settings, and results.
Keeping the view separate makes the generation logic testable without Streamlit.
"""

from __future__ import annotations

import time
from collections.abc import Sequence

import streamlit as st

from canvas_copilot import ui
from canvas_copilot.core import model_registry as mr
from canvas_copilot.modes import image_generation as ig
from canvas_copilot.modes import prompt_editor as pe
from canvas_copilot.modes import prompt_mentions as pm

logger = ig.logger

MJ_ASPECT_OPTIONS = ig.MJ_ASPECT_OPTIONS


def _remember_reference_names(names: Sequence[str]) -> None:
    """Track composer-seen filenames so removed mentions stay validatable."""
    known = st.session_state.setdefault("ig_reference_known_names", [])
    seen = {name.casefold() for name in known}
    for name in names:
        if not name:
            continue
        key = name.casefold()
        if key not in seen:
            known.append(name)
            seen.add(key)


def _editor_state() -> dict:
    state = st.session_state.get(pe.PROMPT_EDITOR_KEY)
    if isinstance(state, dict):
        editor = state.get("editor")
        if isinstance(editor, dict):
            return editor
    return {}


def _normalize_cursor(raw) -> dict[str, int] | None:
    if not isinstance(raw, dict):
        return None
    start = raw.get("start")
    end = raw.get("end", start)
    if not isinstance(start, (int, float)) or not isinstance(end, (int, float)):
        return None
    start_int = max(0, int(start))
    end_int = max(0, int(end))
    if start_int > end_int:
        start_int, end_int = end_int, start_int
    return {"start": start_int, "end": end_int}


def _current_prompt_selection() -> tuple[int, int] | None:
    cursor = _normalize_cursor(st.session_state.get("ig_prompt_cursor"))
    if cursor is None:
        return None
    return cursor["start"], cursor["end"]


def _set_prompt_cursor(caret: int) -> None:
    st.session_state["ig_prompt_cursor"] = {"start": caret, "end": caret}


def _on_prompt_editor_change() -> None:
    """Sync the component's committed value and caret into canonical session keys."""
    editor = _editor_state()
    value = editor.get("value")
    if isinstance(value, str):
        st.session_state["image_gen_prompt"] = value
    cursor = _normalize_cursor(editor.get("cursor"))
    if cursor is not None:
        st.session_state["ig_prompt_cursor"] = cursor
    st.session_state["ig_pending_mentions"] = []
    st.session_state["ig_pending_removals"] = []


def _queue_pending_mentions(names: Sequence[str]) -> None:
    """Queue upload mentions for the editor JS to insert at the live caret."""
    if not names:
        return
    pending = list(st.session_state.get("ig_pending_mentions", []))
    pending.extend(names)
    st.session_state["ig_pending_mentions"] = pending
    st.session_state["ig_pending_mentions_id"] = (
        int(st.session_state.get("ig_pending_mentions_id", 0)) + 1
    )


def _queue_pending_removals(
    removed_names: Sequence[str],
    remaining_names: Sequence[str],
) -> None:
    """Queue mentions for deleted references, keeping names still attached."""
    remaining = {name.casefold() for name in remaining_names if name}
    pending = list(st.session_state.get("ig_pending_removals", []))
    seen = {name.casefold() for name in pending}
    added = False
    for name in removed_names:
        if not name:
            continue
        key = name.casefold()
        if key in remaining or key in seen:
            continue
        pending.append(name)
        seen.add(key)
        added = True
    if added:
        st.session_state["ig_pending_removals"] = pending
        st.session_state["ig_pending_mentions_id"] = (
            int(st.session_state.get("ig_pending_mentions_id", 0)) + 1
        )


def _insert_mention(name: str) -> None:
    """Insert one reference mention at the prompt caret or replace selection."""
    prompt = st.session_state.get("image_gen_prompt", "")
    updated, caret = pm.insert_mention(prompt, name, _current_prompt_selection())
    st.session_state["image_gen_prompt"] = updated
    _set_prompt_cursor(caret)


def _on_reference_upload_change() -> None:
    """Queue mentions for added uploads and removals for deleted uploads."""
    files = st.session_state.get("image_gen_reference_files") or []
    _remember_reference_names([file.name for file in files])
    previous_ids = set(st.session_state.get("ig_reference_synced_ids", []))
    previous_names_by_id = dict(st.session_state.get("ig_reference_file_names", {}))
    current_names_by_id = {file.file_id: file.name for file in files}
    new_names = [
        name for file_id, name in current_names_by_id.items()
        if file_id not in previous_ids
    ]
    removed_names = [
        name for file_id, name in previous_names_by_id.items()
        if file_id not in current_names_by_id
    ]
    handoff_image = st.session_state.get("handoff_image")
    remaining_names = list(current_names_by_id.values())
    if handoff_image and handoff_image.get("name"):
        remaining_names.append(handoff_image["name"])
    _queue_pending_mentions(new_names)
    _queue_pending_removals(removed_names, remaining_names)
    st.session_state["ig_reference_synced_ids"] = list(current_names_by_id)
    st.session_state["ig_reference_file_names"] = current_names_by_id


def _render_mention_button(name: str, key: str) -> None:
    prompt = st.session_state.get("image_gen_prompt", "")
    st.button(
        pm.mention_token(name),
        key=key,
        on_click=_insert_mention,
        args=(name,),
        disabled=pm.contains_mention(prompt, name),
        help="Insert this reference mention at the prompt cursor.",
        width="stretch",
    )


def _render_reference_previews(reference_files) -> None:
    if not reference_files:
        return
    for start in range(0, len(reference_files), 3):
        columns = st.columns(3, gap="small")
        for column, index, file in zip(
            columns, range(start, start + 3), reference_files[start : start + 3]
        ):
            with column:
                st.image(file, caption=file.name, width="stretch")
                _render_mention_button(file.name, key=f"ig_insert_mention_{index}")


def _render_reference_section(spec) -> tuple[list, bool]:
    reference_help = (
        f"Attach up to {spec.max_reference_images} reference images (PNG, JPEG, or WEBP, "
        "under 50MB each). The model uses them as style, subject, or composition references."
    )
    caption = (
        f"Reference images (optional) — drop files here or browse. {spec.label} accepts up to "
        f"{spec.max_reference_images} reference images (PNG, JPEG, or WEBP, under 50MB each)."
    )
    if spec.references_in_prompt:
        reference_help += (
            " Their URLs are added at the start of your prompt (Midjourney's native image-to-image)."
        )
        caption += " Their URLs are added to the start of your prompt."

    st.caption(caption)
    # Stable key: model-specific help text changes when the model changes, so
    # an unkeyed uploader would reset and drop the uploaded references.
    reference_files = st.file_uploader(
        "Reference images",
        type=["png", "jpg", "jpeg", "webp"],
        accept_multiple_files=True,
        key="image_gen_reference_files",
        help=reference_help,
        label_visibility="collapsed",
        on_change=_on_reference_upload_change,
    )
    _remember_reference_names([file.name for file in reference_files or []])
    _render_reference_previews(reference_files)

    # Image handed off from Prompt Generation ("Use in Image Generation").
    # Streamlit's uploader can't be pre-filled, so the image travels via
    # session state and stays attached until removed or replaced.
    if st.session_state.get("pending_handoff_image"):
        st.session_state["handoff_image"] = st.session_state.pop("pending_handoff_image")
    remove_handoff = False
    handoff_image = st.session_state.get("handoff_image")
    if handoff_image:
        _remember_reference_names([handoff_image["name"]])
        st.divider()
        st.image(
            handoff_image["bytes"],
            caption=f"{handoff_image['name']} · attached from Prompt Generation",
            width="stretch",
        )
        mention_column, remove_column = st.columns(2, gap="small")
        with mention_column:
            _render_mention_button(handoff_image["name"], key="ig_insert_handoff_mention")
        with remove_column:
            if st.button(
                "Remove attached image",
                key="ig_remove_handoff_image",
                icon=":material/close:",
                width="stretch",
            ):
                handoff_name = handoff_image["name"]
                st.session_state.pop("handoff_image", None)
                _queue_pending_removals(
                    [handoff_name],
                    [file.name for file in reference_files or []],
                )
                remove_handoff = True

    return reference_files, remove_handoff


def _render_prompt_composer(spec) -> list:
    """Render the prompt textarea and integrated reference drop zone in one card."""
    with st.container(border=True):
        ui.section(
            "Prompt",
            "Describe the image you want. Type @filename to point at a specific reference image.",
        )
        # Populate the lower reference slot first so widget callbacks can update
        # `image_gen_prompt` before the prompt textarea is instantiated.
        prompt_slot = st.container()
        reference_slot = st.container()
        with reference_slot:
            reference_files, remove_handoff = _render_reference_section(spec)
        with prompt_slot:
            pe.prompt_editor(
                value=st.session_state.get("image_gen_prompt", ""),
                placeholder="A quiet harbor at dawn, fishing boats resting on glassy water…",
                cursor=_normalize_cursor(st.session_state.get("ig_prompt_cursor")),
                pending_mentions=st.session_state.get("ig_pending_mentions", []),
                pending_removals=st.session_state.get("ig_pending_removals", []),
                pending_id=int(st.session_state.get("ig_pending_mentions_id", 0)),
                on_change=_on_prompt_editor_change,
            )
        # Rerun only after the prompt textarea rendered this pass, otherwise
        # Streamlit drops its widget state when the run stops early.
        if remove_handoff:
            st.rerun()
    return reference_files


def _render_settings() -> dict[str, object]:
    """Render every output control and return the values the request needs."""
    settings: dict[str, object] = {}

    with st.container(border=True):
        ui.section("Output settings", "Model, geometry, and per-model controls.")

        model_id = st.selectbox(
            "Model",
            list(mr.EVOLINK_MODELS),
            format_func=lambda mid: mr.EVOLINK_MODELS[mid].label,
            key="ig_model_id",
            index=0,
        )
        spec = mr.EVOLINK_MODELS[model_id]
        settings["spec"] = spec

        size_menu = dict(spec.size_options) if spec.size_options else None
        aspect_menu = MJ_ASPECT_OPTIONS if spec.aspect_via_prompt else None
        quality_menu = dict(spec.quality_options) if spec.quality_options else None
        quality_index = list(quality_menu).index(spec.quality_default) if quality_menu else 0
        resolution_menu = dict(spec.resolution_options) if spec.resolution_options else None
        speed_menu = dict(spec.speed_options) if spec.speed_options else None

        if size_menu:
            settings["size"] = st.selectbox(
                "Size",
                list(size_menu),
                format_func=size_menu.get,
                key=f"ig_size_{spec.model_id}",
            )
        elif aspect_menu:
            settings["size"] = st.selectbox(
                "Aspect ratio (added as --ar to the prompt)",
                [value for value, _ in aspect_menu],
                format_func=dict(aspect_menu).get,
                key=f"ig_aspect_{spec.model_id}",
            )
        else:
            settings["size"] = "auto"

        if quality_menu:
            settings["quality"] = st.selectbox(
                "Quality",
                list(quality_menu),
                format_func=quality_menu.get,
                index=quality_index,
                help="Rendering quality — higher tiers cost more output tokens.",
            )
        else:
            st.caption("Quality is controlled by the resolution tier.")
            settings["quality"] = None

        if resolution_menu:
            settings["resolution"] = st.selectbox(
                "Resolution",
                list(resolution_menu),
                format_func=resolution_menu.get,
                index=list(resolution_menu).index(spec.resolution_default),
            )
        else:
            settings["resolution"] = None

        if speed_menu:
            settings["speed"] = st.selectbox(
                "Speed",
                list(speed_menu),
                format_func=speed_menu.get,
                index=0,
                help="Draft returns 24 lightweight 0.5K sketch images instead of 4 finished ones.",
            )
        else:
            settings["speed"] = None

        if spec.max_variations > 1:
            settings["variations"] = st.slider(
                "Variations",
                min_value=1,
                max_value=spec.max_variations,
                value=1,
                help="Generate multiple candidates in one request. Each variation is an additional API cost.",
            )
        elif spec.references_in_prompt:
            st.caption("Midjourney returns 4 images per generation (24 in Draft mode).")
            settings["variations"] = None
        else:
            st.caption("This model returns one image per request.")
            settings["variations"] = None

        if not spec.supports_output_format:
            st.caption("PNG (fixed by this model)")
            settings["output_format"] = "png"
        else:
            format_menu = dict(spec.output_format_options or ig.FORMAT_OPTIONS)
            settings["output_format"] = st.selectbox(
                "Format",
                list(format_menu),
                format_func=format_menu.get,
                help="JPEG renders faster than PNG.",
            )

        if spec.supports_negative_prompt:
            settings["negative_prompt"] = st.text_area(
                "Negative prompt (optional)",
                key="ig_negative_prompt",
                placeholder="low resolution, extra fingers, watermark…",
                height=70,
                help="Content to keep out of the image (max 500 characters).",
            ) or None
        else:
            settings["negative_prompt"] = None

        submitted = st.button(
            "Generate",
            type="primary",
            icon=":material/brush:",
            width="stretch",
        )

    settings["submitted"] = submitted
    return settings


def _generate(
    ctx,
    settings: dict[str, object],
    prompt: str,
    reference_files,
) -> None:
    spec = settings["spec"]
    output_format = settings["output_format"]

    cleaned_prompt = prompt.strip()
    if not cleaned_prompt:
        st.warning("Please enter a prompt describing the image you want to create.")
        return

    input_records = ig.collect_input_records(
        reference_files, st.session_state.get("handoff_image")
    )
    too_many = ig.validate_reference_count(spec, len(input_records))
    if too_many:
        st.warning(too_many)
        return

    names = [record["name"] for record in input_records]
    known_names = st.session_state.get("ig_reference_known_names", [])
    missing = pm.missing_mentions(cleaned_prompt, names, known_names)
    if missing:
        st.warning(
            f"Prompt references {', '.join(missing)} but no attached reference image matches. "
            "Attach the matching image or remove the mention before generating."
        )
        return

    resolved_prompt = pm.resolve_mentions(cleaned_prompt, names)

    try:
        start_time = time.perf_counter()
        logger.info(
            "Image generation started (model=%s, size=%s, n=%s, refs=%d)",
            spec.model_id,
            settings["size"],
            settings["variations"],
            len(input_records),
        )
        with st.spinner("Painting your image…"):
            progress_bar = st.progress(0)
            generated_images = ig.generate_images(
                ctx.api_key,
                spec,
                resolved_prompt,
                input_records,
                size=settings["size"],
                quality=settings["quality"],
                n=settings["variations"],
                output_format=output_format if spec.supports_output_format else None,
                resolution=settings["resolution"],
                model_params={"speed": settings["speed"]} if settings["speed"] else None,
                negative_prompt=settings["negative_prompt"],
                on_progress=lambda task: progress_bar.progress(
                    min(int(task.get("progress") or 0), 100)
                ),
            )
            progress_bar.progress(100)
        logger.info(
            "Image generation finished: %d image(s) in %.1fs",
            len(generated_images),
            time.perf_counter() - start_time,
        )
        st.session_state["last_images"] = generated_images
        st.session_state["last_prompt"] = resolved_prompt
        st.session_state["last_format"] = output_format
        st.toast(
            f"{len(generated_images)} image(s) ready",
            icon=":material/check_circle:",
        )
    except Exception as exc:  # noqa: BLE001 — surface any API failure in the UI
        logger.error("Image generation failed: %s", exc)
        st.error(f"Image generation failed: {exc}")


def _render_results() -> None:
    if not st.session_state.get("last_images"):
        ui.empty_state(
            "Nothing painted yet",
            "Describe a scene, attach references if you have them, then press Generate. Results stay here across downloads.",
        )
        return

    display_format = st.session_state.get("last_format", "png")
    image_mime = ig.FORMAT_MIME.get(display_format, "image/png")
    last_images = st.session_state["last_images"]
    prompt_caption = st.session_state.get("last_prompt", "")

    st.divider()
    ui.section("Results", f"{len(last_images)} image(s) · {display_format.upper()}")
    with st.expander("Prompt used"):
        st.code(prompt_caption, language="text", wrap_lines=True)

    if len(last_images) == 1:
        st.image(last_images[0], width="stretch")
        st.download_button(
            "Download image",
            data=last_images[0],
            file_name=f"generated_image.{display_format}",
            mime=image_mime,
            icon=":material/download:",
            width="stretch",
        )
        return

    for row in range(0, len(last_images), 2):
        tiles = st.columns(2, gap="medium")
        for tile, index in zip(tiles, range(row, row + 2)):
            if index >= len(last_images):
                continue
            with tile:
                st.image(last_images[index], caption=f"Variant {index + 1}", width="stretch")
                st.download_button(
                    f"Download #{index + 1}",
                    data=last_images[index],
                    file_name=f"generated_image_{index + 1}.{display_format}",
                    mime=image_mime,
                    key=f"download_{index}",
                    icon=":material/download:",
                    width="stretch",
                )


def render_mode(ctx) -> None:
    """Render the Image Generation workspace."""
    left, right = st.columns([1.15, 0.85], gap="large")

    # The model selector lives in the settings card, but references need the
    # model's cap for their help text. Read the current selection first so the
    # left card can render before the right card.
    current_id = st.session_state.get("ig_model_id", next(iter(mr.EVOLINK_MODELS)))
    spec_for_refs = mr.EVOLINK_MODELS.get(current_id, next(iter(mr.EVOLINK_MODELS.values())))

    with left:
        reference_files = _render_prompt_composer(spec_for_refs)

    with right:
        settings = _render_settings()

    if settings["submitted"]:
        _generate(ctx, settings, st.session_state.get("image_gen_prompt", ""), reference_files)

    _render_results()
