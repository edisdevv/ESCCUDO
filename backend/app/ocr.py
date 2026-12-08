from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pytesseract
from PIL import Image, ImageOps

from . import config

pytesseract.pytesseract.tesseract_cmd = config.TESSERACT_CMD


@dataclass
class Word:
    text: str
    start: int
    end: int
    x: int
    y: int
    w: int
    h: int
    conf: float


@dataclass
class OcrResult:
    text: str
    words: list[Word]


def prepare_image(image: Image.Image) -> Image.Image:
    image = ImageOps.exif_transpose(image)
    if image.mode != "RGB":
        image = image.convert("RGB")
    return image


def _tesseract_config() -> str:
    return ""


def _maybe_invert(image: Image.Image) -> Image.Image:
    gray = image.convert("L")
    histogram = gray.histogram()
    total = sum(histogram)
    if total == 0:
        return image
    mean = sum(value * count for value, count in enumerate(histogram)) / total
    if mean < 95:
        return ImageOps.invert(image.convert("RGB"))
    return image


def assemble(tokens: list[dict]) -> OcrResult:
    text = ""
    words: list[Word] = []
    for token_data in tokens:
        token = (token_data.get("text") or "").strip()
        if not token:
            continue
        if text:
            text += " "
        start = len(text)
        text += token
        end = len(text)
        words.append(
            Word(
                text=token,
                start=start,
                end=end,
                x=int(round(token_data["x"])),
                y=int(round(token_data["y"])),
                w=int(round(token_data["w"])),
                h=int(round(token_data["h"])),
                conf=float(token_data.get("conf", -1)),
            )
        )
    return OcrResult(text=text, words=words)


def ocr_image(image: Image.Image) -> OcrResult:
    ocr_source = _maybe_invert(image)
    data = pytesseract.image_to_data(
        ocr_source,
        lang=config.OCR_LANG,
        config=_tesseract_config(),
        output_type=pytesseract.Output.DICT,
    )
    tokens = []
    count = len(data.get("text", []))
    for index in range(count):
        try:
            conf = float(data["conf"][index])
        except (TypeError, ValueError):
            conf = -1.0
        tokens.append(
            {
                "text": data["text"][index],
                "x": data["left"][index],
                "y": data["top"][index],
                "w": data["width"][index],
                "h": data["height"][index],
                "conf": conf,
            }
        )
    return assemble(tokens)


def bbox_for_span(result: OcrResult, start: int, end: int) -> Optional[dict]:
    selected = [w for w in result.words if w.end > start and w.start < end]
    if not selected:
        return None
    x0 = min(w.x for w in selected)
    y0 = min(w.y for w in selected)
    x1 = max(w.x + w.w for w in selected)
    y1 = max(w.y + w.h for w in selected)
    return {"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}
