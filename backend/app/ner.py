"""NER local opcional (spaCy). Si el modelo no está disponible, la app sigue
funcionando y los nombres/direcciones se detectan solo por reglas."""
from __future__ import annotations

import threading
from typing import Optional

_STOP_NAMES = {
    "hola", "buenos", "buenas", "dias", "días", "tardes", "noches", "gracias",
    "senor", "señor", "senora", "señora", "estimado", "estimada", "atentamente",
    "saludos", "cordiales", "doctor", "doctora", "don", "dona", "doña",
    "gobierno", "region", "región", "republica", "república", "chile",
}

_ADDRESS_KEYWORDS = (
    "calle", "avenida", "av.", "av ", "pasaje", "pje", "camino", "ruta",
    "villa", "poblacion", "población", "condominio", "edificio", "block",
)

_lock = threading.Lock()
_nlp = None
_loaded = False


def _get_nlp():
    global _nlp, _loaded
    if _loaded:
        return _nlp
    with _lock:
        if _loaded:
            return _nlp
        try:
            import spacy

            _nlp = spacy.load("es_core_news_sm")
        except Exception:
            _nlp = None
        _loaded = True
    return _nlp


def available() -> bool:
    return _get_nlp() is not None


def _looks_like_address(text: str) -> bool:
    lowered = text.lower()
    if any(keyword in lowered for keyword in _ADDRESS_KEYWORDS):
        return True
    return False


def _is_probable_name(text: str) -> bool:
    cleaned = text.strip().strip(",.;:¡!¿?")
    if len(cleaned) < 3:
        return False
    if cleaned.lower() in _STOP_NAMES:
        return False
    tokens = cleaned.split()
    if len(tokens) == 1 and tokens[0].lower() in _STOP_NAMES:
        return False
    # Una entidad que cruza un salto de linea suele fusionar dos lineas
    # distintas (por ejemplo el nombre de un chat con el saludo inicial:
    # "Juan\nHola!"). Si ademas trae una palabra de cortesia, se descarta.
    if "\n" in cleaned:
        parts = [p.strip().strip(",.;:¡!¿?").lower() for p in cleaned.split("\n")]
        if any(part in _STOP_NAMES for part in parts):
            return False
    return True


def _first_line_segment(text: str, start: int, end: int) -> tuple[str, int, int]:
    """Recorta una entidad a su primera linea.

    Sin esto, el NER fusiona el final de una linea con el inicio de la
    siguiente ("Avenida Siempre Viva 742\\nEres") y el recuadro del hallazgo
    termina cubriendo texto que no pertenece a la direccion."""
    newline = text.find("\n", start, end)
    if newline == -1:
        return text[start:end].strip(), start, end
    segment = text[start:newline]
    stripped = segment.strip()
    if not stripped:
        return "", start, start
    offset = segment.index(stripped)
    return stripped, start + offset, start + offset + len(stripped)


def entities(text: str) -> list[tuple[str, str, int, int]]:
    nlp = _get_nlp()
    if nlp is None or not text:
        return []
    try:
        doc = nlp(text)
    except Exception:
        return []
    found: list[tuple[str, str, int, int]] = []
    for ent in doc.ents:
        value, start, end = _first_line_segment(text, ent.start_char, ent.end_char)
        if not value:
            continue
        if ent.label_ == "PER" and _is_probable_name(value):
            found.append(("name", value, start, end))
        elif ent.label_ == "LOC" and _looks_like_address(value):
            found.append(("address", value, start, end))
    return found
