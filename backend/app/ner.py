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
    # encabezados de tablas y terminos medicos/contractuales frecuentes
    "nombre", "completo", "rut", "telefono", "teléfono", "correo", "correos",
    "direccion", "dirección", "usuario", "usuarios", "contrasena", "contraseña",
    "password", "titular", "vence", "cvv", "cuenta", "monto", "fecha", "datos",
    "personales", "bancarios", "credenciales", "diagnostico", "diagnóstico",
    "alergias", "prevision", "previsión", "medicamentos", "transferencias",
    "contrato", "arrendador", "arrendataria", "paciente", "cliente", "clientes",
    "registro", "confidencial", "banco", "total",
    # ciudades frecuentes (no son nombres de personas)
    "concepcion", "concepción", "talcahuano", "santiago", "temuco", "valdivia",
    "vina", "viña", "mar", "hualpen", "hualpén", "chiguayante", "chillan",
    "chillán", "angeles", "ángeles",
}

_ADDRESS_KEYWORDS = (
    "calle", "avenida", "av.", "av", "pasaje", "pje", "pje.", "camino", "ruta",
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
    if any(ch.isdigit() for ch in cleaned):
        return False
    tokens = [p.strip(",.;:¡!¿?").lower() for p in cleaned.split() if p.strip(",.;:¡!¿?")]
    if not tokens:
        return False
    first_word = tokens[0]
    if first_word in _ADDRESS_KEYWORDS:
        return False
    if cleaned.lower() in _STOP_NAMES:
        return False
    if all(token in _STOP_NAMES for token in tokens):
        return False
    if len(tokens) == 1 and tokens[0] in _STOP_NAMES:
        return False
    return True


def _split_entity(text: str, start: int, end: int) -> list[tuple[str, int, int]]:
    """Parte una entidad que cruza saltos de linea en segmentos por linea.

    spaCy suele fusionar el final de un renglon con el inicio del siguiente
    ("Constanza Javiera\\nAraya Mella" o "Avenida Siempre Viva 742\\nEres").
    Recortar solo la primera linea perdia la mitad del nombre; en cambio se
    divide por linea y cada segmento se valida por separado."""
    raw = text[start:end]
    if "\n" not in raw:
        stripped = raw.strip()
        if not stripped:
            return []
        offset = raw.index(stripped)
        return [(stripped, start + offset, start + offset + len(stripped))]
    segments: list[tuple[str, int, int]] = []
    offset = start
    for line in raw.split("\n"):
        stripped = line.strip()
        if stripped:
            local = line.index(stripped)
            segments.append((stripped, offset + local, offset + local + len(stripped)))
        offset += len(line) + 1
    return segments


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
        for value, start, end in _split_entity(text, ent.start_char, ent.end_char):
            if ent.label_ == "PER" and _is_probable_name(value):
                found.append(("name", value, start, end))
            elif ent.label_ == "LOC" and _looks_like_address(value):
                found.append(("address", value, start, end))
    return found
