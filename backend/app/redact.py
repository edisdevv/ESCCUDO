from __future__ import annotations

from typing import Iterable

from PIL import Image, ImageDraw

from .detectors import mask_for


def _clamp_box(image: Image.Image, box: dict, pad: int = 2) -> tuple[int, int, int, int]:
    x0 = max(0, int(box["x"]) - pad)
    y0 = max(0, int(box["y"]) - pad)
    x1 = min(image.width, int(box["x"]) + int(box["w"]) + pad)
    y1 = min(image.height, int(box["y"]) + int(box["h"]) + pad)
    if x1 <= x0:
        x1 = min(image.width, x0 + 1)
    if y1 <= y0:
        y1 = min(image.height, y0 + 1)
    return x0, y0, x1, y1


def _pixelate_region(image: Image.Image, rect: tuple[int, int, int, int]) -> None:
    x0, y0, x1, y1 = rect
    region = image.crop(rect)
    if region.width < 2 or region.height < 2:
        ImageDraw.Draw(image).rectangle(rect, fill=(0, 0, 0))
        return
    # coarse blocks so text is not readable through pixelation
    pixel_size = max(12, min(region.width, region.height) // 2, 28)
    small_w = max(1, region.width // pixel_size)
    small_h = max(1, region.height // pixel_size)
    small = region.resize((small_w, small_h), Image.Resampling.BILINEAR)
    pixelated = small.resize(region.size, Image.Resampling.NEAREST)
    # add a darkening pass to further hide content
    overlay = Image.new("RGB", region.size, (0, 0, 0))
    pixelated = Image.blend(pixelated, overlay, 0.45)
    image.paste(pixelated, (x0, y0))


def apply_redactions(image: Image.Image, boxes: Iterable[dict], style: str = "black") -> Image.Image:
    result = image.copy()
    draw = ImageDraw.Draw(result)
    for box in boxes:
        rect = _clamp_box(result, box)
        if style == "pixelate":
            _pixelate_region(result, rect)
        else:
            draw.rectangle(rect, fill=(0, 0, 0))
    return result


def redact_text(text: str, findings: list[dict]) -> str:
    spans = []
    for finding in findings:
        start = finding.get("start")
        end = finding.get("end")
        if start is None or end is None:
            continue
        spans.append((int(start), int(end), mask_for(finding["type"])))
    if not spans:
        return text
    spans.sort(key=lambda item: item[0])
    output: list[str] = []
    cursor = 0
    for start, end, replacement in spans:
        if start < cursor:
            continue
        output.append(text[cursor:start])
        output.append(replacement)
        cursor = end
    output.append(text[cursor:])
    return "".join(output)


def images_to_pdf(image_paths: list[str], output_path: str) -> None:
    if not image_paths:
        raise ValueError("No hay páginas para generar el PDF")
    images = []
    for path in image_paths:
        with Image.open(path) as img:
            images.append(img.convert("RGB").copy())
    first, rest = images[0], images[1:]
    first.save(output_path, "PDF", save_all=True, append_images=rest, resolution=150.0)
