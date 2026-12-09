from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

import phonenumbers
from phonenumbers import PhoneNumberMatcher


@dataclass
class RawMatch:
    type: str
    value: str
    start: int
    end: int


TYPE_META = {
    "rut": {
        "label": "RUT",
        "severity": "alta",
        "reason": (
            "El RUT identifica de forma única a una persona en Chile. Con él se pueden "
            "hacer trámites, consultar datos personales y, combinado con otra información, "
            "facilitar fraude o suplantación de identidad."
        ),
    },
    "email": {
        "label": "Correo electrónico",
        "severity": "media",
        "reason": (
            "Un correo permite contactarte directamente, enviar phishing dirigido e "
            "intentar restablecer contraseñas de tus cuentas. El phishing es una de las "
            "principales vías de robo de cuentas."
        ),
    },
    "phone": {
        "label": "Teléfono",
        "severity": "media",
        "reason": (
            "Un número de teléfono facilita acoso, spam, estafas telefónicas (vishing) e "
            "ingeniería social, sobre todo si se vincula con tu nombre u otros datos."
        ),
    },
    "card": {
        "label": "Tarjeta bancaria",
        "severity": "alta",
        "reason": (
            "El número de una tarjeta de crédito o débito, junto con la fecha y el CVV, "
            "permite realizar cargos no autorizados y fraudes financieros."
        ),
    },
    "ip": {
        "label": "Dirección IP",
        "severity": "baja",
        "reason": (
            "Una dirección IP puede revelar tu ubicación aproximada y tu proveedor de "
            "internet, y sirve para rastrear actividad o intentar ataques dirigidos."
        ),
    },
    "name": {
        "label": "Nombre",
        "severity": "alta",
        "reason": (
            "El nombre completo identifica a una persona y, combinado con otros datos, "
            "permite suplantación de identidad, búsquedas sobre tu persona y contacto no deseado."
        ),
    },
    "address": {
        "label": "Dirección",
        "severity": "media",
        "reason": (
            "Una dirección revela dónde vives o trabajas. Puede usarse para ubicarte "
            "físicamente, acosarte o planificar delitos como robos."
        ),
    },
    "inappropriate_sexual": {
        "label": "Contenido sexual",
        "severity": "alta",
        "reason": "Contiene lenguaje o referencia sexual explícita que puede ser inapropiado para compartir en contextos laborales, educativos o públicos.",
    },
    "inappropriate_insult": {
        "label": "Lenguaje ofensivo",
        "severity": "media",
        "reason": "Contiene insultos o lenguaje agresivo que puede resultar ofensivo, dañino o inapropiado en una conversación.",
    },
    "inappropriate_hate": {
        "label": "Discurso de odio",
        "severity": "alta",
        "reason": "Contiene términos discriminatorios o de odio dirigidos a personas o grupos, lo cual es inapropiado y puede ser dañino.",
    },
    "inappropriate_violence": {
        "label": "Amenaza/violencia",
        "severity": "alta",
        "reason": "Contiene amenazas, incitación a la violencia o referencias a daño físico, lo cual es grave e inapropiado.",
    },
    "inappropriate_image": {
        "label": "Imagen inapropiada",
        "severity": "alta",
        "reason": "Se detectó posible desnudez o contenido sexual explícito en la imagen. Se recomienda censurarlo antes de compartir.",
    },
    "secret": {
        "label": "Clave/Secreto",
        "severity": "alta",
        "reason": "Contiene una posible contraseña, clave o token. Exponer credenciales permite acceso no autorizado a cuentas o sistemas.",
    },
}

_PRIORITY = {
    "card": 100,
    "rut": 90,
    "secret": 95,
    "email": 80,
    "ip": 70,
    "phone": 60,
    "name": 50,
    "address": 40,
    "inappropriate_violence": 95,
    "inappropriate_hate": 95,
    "inappropriate_sexual": 85,
    "inappropriate_insult": 55,
    "inappropriate_image": 100,
}

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
RUT_RE = re.compile(r"\b\d{1,2}\.?\d{3}\.?\d{3}[-]?[0-9kK]\b")
CARD_RE = re.compile(r"\b(?:\d[ \-]?){12,18}\d\b")
IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")

PHONE_CL_MOBILE_RE = re.compile(r"(?<!\d)(?:\+?56[\s\-]?)?9[\s\-]?\d{4}[\s\-]?\d{4}(?!\d)")
PHONE_CL_LAND_RE = re.compile(r"(?<!\d)(?:\+?56[\s\-]?)?2[\s\-]?\d{4}[\s\-]?\d{4}(?!\d)")
PHONE_INTL_RE = re.compile(r"(?<![\d+])\+\d[\d\s\-().]{6,}\d(?!\d)")

_NAME_TOKEN = r"(?:[A-ZÁÉÍÓÚÑÜ][a-záéíóúñü]+|[A-ZÁÉÍÓÚÑÜ]{2,})"
_NAME_FULL = _NAME_TOKEN + r"(?:\s+" + _NAME_TOKEN + r"){0,3}"
NAME_LABEL_RE = re.compile(
    r"(?i:mi nombre es|nombre(?:\s+completo)?|me llamo)\s*[:\-]?\s*(" + _NAME_FULL + r")"
)
TITLE_RE = re.compile(r"(?:Sr\.?|Sra\.?|Srta\.?|Don|Doña)\s+(" + _NAME_FULL + r")")
STREET_RE = re.compile(
    r"(?i:(?:av\.?|avenida|calle|pasaje|pje\.?|camino|ruta|villa|poblaci[oó]n)[ \t]+"
    r"[A-Za-zÁÉÍÓÚÑÜáéíóúñü.]{2,25}(?:[ \t]+[A-Za-zÁÉÍÓÚÑÜáéíóúñü.]{1,20}){0,4}[ \t]+\d{1,5})"
)

_NAME_HEADER_WORDS = {
    "nombre", "completo", "nombres", "rut", "telefono", "teléfono", "correo",
    "correos", "direccion", "dirección", "usuario", "usuarios", "contrasena",
    "contraseña", "password", "titular", "vence", "cvv", "cuenta", "monto",
    "fecha", "datos", "bancarios", "credenciales", "torre", "oficina", "anexo",
}

SECRET_LABEL_RE = re.compile(
    r"(?i:(?:password|pass|contrase(?:n|ñ)a|clave|token|api[\s_-]?key|secret|secreto|pwd))\s*[:=][ \t]*([^\s,;]{4,64})"
)
SECRET_VALUE_RE = re.compile(r"\b(?:sk-[A-Za-z0-9]{16,}|AIza[0-9A-Za-z\-_]{20,}|ghp_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})\b")


def _rut_check_digit(body: str) -> str:
    total = 0
    multiplier = 2
    for digit in reversed(body):
        total += int(digit) * multiplier
        multiplier = multiplier + 1 if multiplier < 7 else 2
    remainder = 11 - (total % 11)
    if remainder == 11:
        return "0"
    if remainder == 10:
        return "K"
    return str(remainder)


def _valid_rut(candidate: str) -> bool:
    cleaned = candidate.replace(".", "").replace(" ", "").upper()
    if "-" in cleaned:
        body, verifier = cleaned.split("-", 1)
    else:
        body, verifier = cleaned[:-1], cleaned[-1]
    if not body.isdigit() or len(body) < 7 or len(body) > 8:
        return False
    return _rut_check_digit(body) == verifier


def _luhn_valid(digits: str) -> bool:
    total = 0
    reverse = digits[::-1]
    for index, char in enumerate(reverse):
        value = int(char)
        if index % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _valid_ipv4(candidate: str) -> bool:
    parts = candidate.split(".")
    if len(parts) != 4:
        return False
    return all(part.isdigit() and 0 <= int(part) <= 255 for part in parts)


def _detect_email(text: str) -> list[RawMatch]:
    return [RawMatch("email", m.group(0), m.start(), m.end()) for m in EMAIL_RE.finditer(text)]


def _detect_rut(text: str) -> list[RawMatch]:
    found = []
    for match in RUT_RE.finditer(text):
        candidate = match.group(0)
        if _valid_rut(candidate):
            found.append(RawMatch("rut", candidate, match.start(), match.end()))
    return found


def _detect_card(text: str) -> list[RawMatch]:
    found = []
    for match in CARD_RE.finditer(text):
        candidate = match.group(0)
        digits = re.sub(r"\D", "", candidate)
        if 13 <= len(digits) <= 19 and _luhn_valid(digits):
            found.append(RawMatch("card", candidate, match.start(), match.end()))
    return found


def _detect_ip(text: str) -> list[RawMatch]:
    found = []
    for match in IPV4_RE.finditer(text):
        candidate = match.group(0)
        if _valid_ipv4(candidate):
            found.append(RawMatch("ip", candidate, match.start(), match.end()))
    return found


def _detect_phone(text: str) -> list[RawMatch]:
    found: list[RawMatch] = []
    for pattern in (PHONE_CL_MOBILE_RE, PHONE_CL_LAND_RE, PHONE_INTL_RE):
        for match in pattern.finditer(text):
            candidate = match.group(0).strip()
            digits = re.sub(r"\D", "", candidate)
            if 8 <= len(digits) <= 15:
                found.append(RawMatch("phone", candidate, match.start(), match.end()))
    try:
        for match in PhoneNumberMatcher(text, None, leniency=phonenumbers.Leniency.VALID):
            try:
                if not phonenumbers.is_valid_number(match.number):
                    continue
            except Exception:
                continue
            found.append(RawMatch("phone", text[match.start : match.end].strip(), match.start, match.end))
    except Exception:
        pass
    return found


def _looks_like_name_header(value: str) -> bool:
    tokens = [t.strip(",.;:()").lower() for t in value.split() if t.strip(",.;:()")]
    return bool(tokens) and all(token in _NAME_HEADER_WORDS for token in tokens)


def _detect_names(text: str) -> list[RawMatch]:
    found: list[RawMatch] = []
    for pattern in (NAME_LABEL_RE, TITLE_RE):
        for match in pattern.finditer(text):
            value = match.group(1).strip()
            if value and not _looks_like_name_header(value):
                found.append(RawMatch("name", value, match.start(1), match.end(1)))
    return found


def _detect_addresses(text: str) -> list[RawMatch]:
    return [
        RawMatch("address", match.group(0).strip(), match.start(), match.end())
        for match in STREET_RE.finditer(text)
    ]


def _detect_secrets(text: str) -> list[RawMatch]:
    found: list[RawMatch] = []
    for match in SECRET_LABEL_RE.finditer(text):
        value = match.group(1).strip().strip("\"'`")
        if value:
            found.append(RawMatch("secret", value, match.start(1), match.end(1)))
    for match in SECRET_VALUE_RE.finditer(text):
        found.append(RawMatch("secret", match.group(0), match.start(), match.end()))
    return found


def _detect_ner(text: str) -> list[RawMatch]:
    try:
        from . import ner

        entities = ner.entities(text)
    except Exception:
        return []
    return [RawMatch(type_, value, start, end) for (type_, value, start, end) in entities]


def _resolve_overlaps(matches: list[RawMatch]) -> list[RawMatch]:
    ordered = sorted(
        matches,
        key=lambda m: (-_PRIORITY.get(m.type, 0), -(m.end - m.start)),
    )
    accepted: list[RawMatch] = []
    for candidate in ordered:
        if all(
            candidate.end <= existing.start or candidate.start >= existing.end
            for existing in accepted
        ):
            accepted.append(candidate)
    accepted.sort(key=lambda m: (m.start, m.end))
    return accepted


def detect(text: str) -> list[RawMatch]:
    if not text:
        return []
    matches: list[RawMatch] = []
    matches.extend(_detect_email(text))
    matches.extend(_detect_rut(text))
    matches.extend(_detect_card(text))
    matches.extend(_detect_ip(text))
    matches.extend(_detect_phone(text))
    matches.extend(_detect_secrets(text))
    matches.extend(_detect_ner(text))
    matches.extend(_detect_names(text))
    matches.extend(_detect_addresses(text))
    return _resolve_overlaps(matches)


def finding_meta(type_: str) -> dict:
    return TYPE_META.get(type_, {"label": type_, "severity": "media", "reason": ""})


def mask_for(type_: str) -> str:
    meta = TYPE_META.get(type_, {})
    label = meta.get("label", "DATO")
    return f"[{label.upper()}]"
