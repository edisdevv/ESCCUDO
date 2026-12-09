from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import pytesseract
from PIL import Image, ImageOps

from . import config

pytesseract.pytesseract.tesseract_cmd = config.TESSERACT_CMD

# Niveles de Tesseract en image_to_data: 1=page, 2=block, 3=paragraph,
# 4=line, 5=word. Solo las palabras (5) sirven para detectar y localizar.
_TESSERACT_WORD_LEVEL = 5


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


def _enhance_contrast(image: Image.Image) -> Image.Image:
    """Mejora el contraste para que Tesseract binarice bien.

    Tesseract binariza por luminancia y en imagenes a color (por ejemplo una
    captura de chat con burbujas verdes) descarta zonas completas de texto.
    Trabajar en escala de grises con el contraste estirado recupera esas zonas.
    No cambia el tamano, por lo que las coordenadas siguen siendo validas."""
    return ImageOps.autocontrast(image.convert("L"))


def _group_by_line(tokens: list[dict]) -> list[list[dict]]:
    """Agrupa tokens en lineas usando la linea base (y + h).

    Sin esto, el texto de una captura (por ejemplo un chat) queda pegado en un
    unico bloque y el NER fusiona palabras que estan en lineas distintas
    ("Juan Hola" en vez de "Juan" + "Hola")."""
    usable = [t for t in tokens if (t.get("text") or "").strip()]
    ordered = sorted(usable, key=lambda t: (float(t["y"]), float(t["x"])))
    lines: list[list[dict]] = []
    bases: list[float] = []
    for tok in ordered:
        height = max(1.0, float(tok.get("h", 1)))
        base = float(tok["y"]) + height
        best_index = -1
        best_delta = None
        for index, line in enumerate(lines):
            heights = sorted(float(t["h"]) for t in line)
            typical = heights[len(heights) // 2]
            tolerance = max(4.0, 0.8 * min(height, typical))
            delta = abs(base - bases[index])
            if delta <= tolerance and (best_delta is None or delta < best_delta):
                best_index = index
                best_delta = delta
        if best_index < 0:
            lines.append([tok])
            bases.append(base)
        else:
            lines[best_index].append(tok)
            group = lines[best_index]
            bases[best_index] = sum(
                float(t["y"]) + float(t["h"]) for t in group
            ) / len(group)
    for line in lines:
        line.sort(key=lambda t: float(t["x"]))
    return lines


def assemble(tokens: list[dict]) -> OcrResult:
    text = ""
    words: list[Word] = []
    for line in _group_by_line(tokens):
        if text:
            text += "\n"
        for token_data in line:
            token = (token_data.get("text") or "").strip()
            if not token:
                continue
            if text and not text.endswith("\n"):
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
    ocr_source = _enhance_contrast(_maybe_invert(image))
    data = pytesseract.image_to_data(
        ocr_source,
        lang=config.OCR_LANG,
        config=_tesseract_config(),
        output_type=pytesseract.Output.DICT,
    )
    tokens = []
    count = len(data.get("text", []))
    levels = data.get("level") or []
    for index in range(count):
        # image_to_data devuelve tambien pagina/bloque/parrafo/linea (levels 1-4).
        # Solo interesan las palabras (level 5): las demas traen cajas gigantes
        # (ej. el bloque completo) que rompen el agrupado por lineas.
        if levels and int(levels[index]) != _TESSERACT_WORD_LEVEL:
            continue
        try:
            conf = float(data["conf"][index])
        except (TypeError, ValueError):
            conf = -1.0
        token_text = (data["text"][index] or "").strip()
        if not token_text:
            continue
        tokens.append(
            {
                "text": token_text,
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
