# Exemplar image-editing prompts

Two finished image-editing prompts follow. EXAMPLE A removes overlaid elements and
restores the hidden artwork (inpainting). EXAMPLE B extends the canvas and paints new
content (outpainting). Both follow the same skeleton: task framing, element-by-element
instructions, restoration or construction guidance, strict preservation requirements,
negative constraints, and an output specification. When writing a new edit prompt, keep
only the sections the requested edit needs, and match this tone, structure, and level of
detail.

## EXAMPLE A — Removal and restoration edit

**Task: Cleanly remove all overlaid screen elements from the provided reference image.**

Use the uploaded image as the exact source image. Perform a high-quality, seamless image
restoration and inpainting edit. The goal is to recover the clean original artwork
underneath the overlaid elements, preserving the existing artwork as faithfully as
possible.

**Elements to remove completely:**

- All overlaid text, wherever it appears, naming the language and style of the lettering.
- Any large emoticons or symbols, named precisely and located by region (e.g. the upper-left corner).
- Any progress or status text, quoted exactly as it appears.
- QR codes and all associated small text, including error descriptions and error codes, quoted exactly.
- Any remaining lettering, interface elements, symbols, or remnants associated with the overlays.

**How to restore the covered areas:**

Reconstruct the hidden artwork using the surrounding pixels and the visual context of the
original image. Continue the existing illustration naturally behind every removed element.

Pay particular attention to:

- **Subject and details:** Preserve every subject's exact appearance — hairstyle, individual hair strands, linework, facial proportions, eye shape, eyelashes, skin shading, and small facial details. Reconstruct any strands or features obscured by the overlays.
- **Background:** Restore the original background exactly — its gradients, glowing highlights, light streaks, atmospheric depth, and illumination.
- **Lighting and color:** Match the existing palette, contrast, glow, reflections, and shading. Preserve the original light direction and bloom.
- **Texture and detail:** Retain the fine linework, delicate gradients, high-frequency details, subtle textures, and crisp edges visible throughout the original image. Avoid smoothing, blurring, or simplifying the illustration.
- **Composition:** Keep the exact original placement, framing, perspective, crop, and aspect ratio. Do not zoom, pan, rotate, extend, or recompose the image.

**Strict preservation requirements:**

This is an image cleanup task, not a redesign. Preserve all unobstructed portions of the
source image exactly as they are. Modify only the areas previously occupied by the
unwanted overlays, blending the reconstructed artwork seamlessly into the surrounding
image. The final result should look as though the overlays were never present in the
first place.

**Do not add:** New text, logos, watermarks, QR codes, UI elements, icons, characters,
accessories, facial features, decorative objects, or other content not supported by the
original image.

**Output:** One clean, high-resolution image matching the source image's original
dimensions, aspect ratio, composition, colors, and artistic detail.

## EXAMPLE B — Extension and outpainting edit

**Task: Extend the existing panoramic cityscape downward using seamless outpainting.**

Use the uploaded image as the exact reference and extend the canvas vertically downward
to reveal a little more of the scene beneath the existing lower edge. Preserve the entire
original image, including every visible cloud, sky gradient, building, rooftop, and
architectural detail.

**Preserve the original composition:**

- The existing content must remain the dominant visual element and retain exactly the same proportion relative to the overall image as in the reference.
- Preserve the original colors, gradients, atmospheric haze, and natural variations in brightness.
- Keep every existing element in its original position, shape, scale, and level of detail.
- Preserve the original lighting, contrast, saturation, highlights, and subtle color grading.
- Do not stretch, compress, shift, repaint, or regenerate any existing part of the image.

**Extend downward, keeping the new content to a strict share of the frame:**

- Strict composition requirement: the newly added content must occupy only a small, explicitly stated share of the final image (for example the bottom 15% of the image height); the rest of the frame stays dominated by the original image.
- Continue the structures cut off at the bottom edge naturally into the new area, completing only what the crop removed.
- Keep the new content understated and sparse, consistent with the scale, perspective, and density of what already exists.
- Do not expand new content upward beyond the stated limit; simplify the new material rather than exceeding it.

**Match the original color palette:**

- Name the palette regions (sky, surfaces, shadows, highlights) and keep them identical to the reference.
- Avoid any change in lighting temperature, saturation, or color grading — no warm orange lighting, no darkened skies, no oversaturated color.

**Seamless blending:**

- The transition between the original image and the new section must be completely seamless: no visible seams, duplicated edges, warped geometry, abrupt perspective changes, or inconsistent lighting.
- Expand the canvas downward rather than zooming out or shrinking the existing image.

**Strict negative constraints:**

Do not modify the original image beyond the stated extension. Do not remove, replace, or
rearrange any existing content. Do not add text, logos, watermarks, people, vehicles,
large signs, mountains, or unrelated objects. Do not exceed the stated share of the frame
with new content.

**Final result:** A seamless, extended image with the original content preserved in full,
plus a small, natural continuation that looks as though the original had simply been
captured with a slightly taller frame.
