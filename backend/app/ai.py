"""Escaneo con IA.

La deteccion local (regex + spaCy + columnas) es la base. Este modulo agrega una
pasada de IA sobre el texto completo del documento para encontrar datos que las
reglas pueden dejar pasar (por ejemplo nombres en tablas irregulares).

La IA local (llama.cpp + GGUF) es la opcion por defecto y viene incluida para
todos los usuarios de la pagina. DeepAI queda como respaldo opcional si existe
DEEPAI_API_KEY. Si la IA falla o no esta disponible, el escaneo continua con la
deteccion local sin interrumpir.
"""
from __future__ import annotations

import json
import re
import unicodedata
import urllib.error
import urllib.request
import uuid
from typing import Any, Iterable

from . import config, local_ai

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)

_TYPE_HELP = {
    "name": "nombres y apellidos completos de personas (nombre + apellido paterno + apellido materno)",
    "rut": "RUT / cedula de identidad chilena",
    "email": "correos electronicos",
    "phone": "numeros de telefono o celular",
    "card": "numeros de tarjeta bancaria",
    "address": "direcciones postales o domicilios",
    "ip": "direcciones IP",
    "secret": "claves, contrasenas, tokens o API keys",
}

_TYPE_ALIASES = {
    "name": "name", "nombres": "name", "nombre": "name", "person": "name",
    "persona": "name", "personas": "name", "fullname": "name",
    "rut": "rut", "ci": "rut", "cedula": "rut", "run": "rut",
    "email": "email", "correo": "email", "correos": "email", "mail": "email",
    "phone": "phone", "telefono": "phone", "telefonos": "phone", "celular": "phone",
    "card": "card", "tarjeta": "card", "creditcard": "card",
    "address": "address", "direccion": "address", "domicilio": "address",
    "ip": "ip", "ipaddress": "ip",
    "secret": "secret", "secreto": "secret", "password": "secret",
    "contrasena": "secret", "clave": "secret", "token": "secret", "apikey": "secret",
}


def provider() -> str:
    """Proveedor de IA efectivo: 'local', 'deepai' u 'off'."""
    if not config.AI_ENABLED:
        return "off"
    choice = config.AI_PROVIDER
    if choice in {"off", "none", "disabled"}:
        return "off"
    if choice in {"local", "llama", "llama.cpp", "llamacpp"}:
        return "local" if local_ai.probe() else "off"
    if choice in {"deepai", "api", "cloud"}:
        return "deepai" if config.DEEPAI_API_KEY else "off"
    # auto: prioriza la IA local incluida; luego la nube si hay key.
    if local_ai.probe():
        return "local"
    if config.DEEPAI_API_KEY:
        return "deepai"
    return "off"


def available() -> bool:
    return provider() != "off"


def model_name() -> str:
    current = provider()
    if current == "local":
        return config.LOCAL_AI_MODEL
    if current == "deepai":
        return config.DEEPAI_MODEL
    return ""


def _normalize_type(value: str) -> str | None:
    nfkd = unicodedata.normalize("NFKD", str(value).strip().lower())
    clean = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    clean = re.sub(r"[^a-z]", "", clean)
    return _TYPE_ALIASES.get(clean)


def _normalize_token(value: str) -> str:
    nfkd = unicodedata.normalize("NFKD", value.lower())
    clean = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]", "", clean)


def _user_prompt(text: str, allowed: Iterable[str]) -> str:
    wanted = [t for t in allowed if t in _TYPE_HELP]
    if not wanted:
        wanted = list(_TYPE_HELP)
    lines = "\n".join(f'- "{t}": {_TYPE_HELP[t]}' for t in wanted)
    return (
        "Extrae TODOS los datos personales sensibles del siguiente texto.\n"
        "Tipos permitidos:\n" + lines + "\n\n"
        "Reglas:\n"
        "- Copia el valor EXACTAMENTE como aparece en el texto (sin corregir ni inventar).\n"
        "- Si un nombre esta partido en dos lineas o en una tabla, une el nombre completo "
        "con sus dos apellidos en un solo valor.\n"
        "- No inventes datos que no esten en el texto. No repitas valores.\n"
        "- Responde SOLO con un objeto JSON, sin explicaciones ni markdown, con la forma:\n"
        '{"findings":[{"type":"name","value":"Nombre Apellido Apellido"}]}\n\n'
        "TEXTO:\n<<<\n" + text + "\n>>>"
    )


def _multipart(fields: dict[str, str]) -> tuple[bytes, str]:
    boundary = "----ESCCUDO" + uuid.uuid4().hex
    parts: list[bytes] = []
    for key, value in fields.items():
        part = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="{key}"\r\n\r\n'
        ).encode("utf-8")
        parts.append(part + str(value).encode("utf-8") + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _messages(text: str, allowed: Iterable[str]) -> list[dict[str, str]]:
    return [
        {
            "role": "system",
            "content": (
                "Eres un detector de datos personales sensibles. Respondes unicamente "
                "con JSON valido, sin texto adicional."
            ),
        },
        {"role": "user", "content": _user_prompt(text, allowed)},
    ]


def _chat_deepai(text: str, allowed: Iterable[str]) -> str:
    messages = _messages(text, allowed)
    fields = {
        "chat_style": "chat",
        "chatHistory": json.dumps(messages, ensure_ascii=False),
        "model": config.DEEPAI_MODEL,
        "session_uuid": str(uuid.uuid4()),
        "sensitivity_request_id": str(uuid.uuid4()),
        "hacker_is_stinky": "very_stinky",
        "enabled_tools": "[]",
    }
    body, content_type = _multipart(fields)
    request = urllib.request.Request(
        config.DEEPAI_URL,
        data=body,
        method="POST",
        headers={
            "api-key": config.DEEPAI_API_KEY,
            "user-agent": _USER_AGENT,
            "origin": "https://deepai.org",
            "referer": "https://deepai.org/chat",
            "content-type": content_type,
            "accept": "*/*",
        },
    )
    with urllib.request.urlopen(request, timeout=config.DEEPAI_TIMEOUT) as response:
        raw = response.read()
    return raw.decode("utf-8", "ignore")


def _post_local(payload: dict) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        config.LOCAL_AI_URL + "/v1/chat/completions",
        data=body,
        method="POST",
        headers={"content-type": "application/json", "accept": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=config.LOCAL_AI_TIMEOUT) as response:
        raw = response.read()
    return json.loads(raw.decode("utf-8", "ignore"))


def _chat_local(text: str, allowed: Iterable[str]) -> str:
    payload = {
        "model": config.LOCAL_AI_MODEL,
        "messages": _messages(text, allowed),
        "temperature": 0.0,
        "max_tokens": 768,
        "stream": False,
        "response_format": {"type": "json_object"},
    }
    try:
        data = _post_local(payload)
    except urllib.error.HTTPError:
        payload.pop("response_format", None)
        data = _post_local(payload)
    choices = data.get("choices") or []
    if not choices:
        return ""
    message = choices[0].get("message") or {}
    return str(message.get("content") or "")


def _chat(text: str, allowed: Iterable[str]) -> str:
    current = provider()
    if current == "local":
        return _chat_local(text, allowed)
    if current == "deepai":
        return _chat_deepai(text, allowed)
    return ""


def _iter_json_items(raw: str) -> list[tuple[str, str]]:
    decoder = json.JSONDecoder()
    collected: list[tuple[str, str]] = []
    index = 0
    length = len(raw)
    while index < length:
        char = raw[index]
        if char not in "[{":
            index += 1
            continue
        try:
            obj, parsed_end = decoder.raw_decode(raw, index)
        except Exception:
            index += 1
            continue
        collected.extend(_collect_items(obj))
        index = max(index + 1, parsed_end)
    return collected


def _collect_items(obj: Any) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    if isinstance(obj, list):
        for item in obj:
            found.extend(_collect_items(item))
        return found
    if isinstance(obj, dict):
        type_value = None
        for key in ("type", "tipo", "category", "categoria", "label", "etiqueta"):
            if isinstance(obj.get(key), str):
                type_value = obj[key]
                break
        value = None
        for key in ("value", "valor", "text", "texto", "match", "coincidencia", "data"):
            if isinstance(obj.get(key), str):
                value = obj[key]
                break
        if type_value and value:
            normalized = _normalize_type(type_value)
            if normalized:
                found.append((normalized, value.strip()))
        for nested_key in ("findings", "results", "resultados", "items", "entities", "entidades"):
            if nested_key in obj:
                found.extend(_collect_items(obj[nested_key]))
    return found


def _chunks(text: str, limit: int) -> list[str]:
    limit = max(1000, limit)
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + limit)
        if end < len(text):
            newline = text.rfind("\n", start, end)
            if newline > start + limit // 2:
                end = newline
        chunks.append(text[start:end])
        start = end
    return chunks


def _allowed_types(allowed: Iterable[str]) -> set[str]:
    enabled = {t for t in allowed if t}
    selected = config.AI_TYPES
    if not selected or "all" in selected or "*" in selected:
        return enabled
    return enabled & selected


def detect_values(text: str, allowed: Iterable[str]) -> list[tuple[str, str]]:
    """Devuelve pares (tipo, valor) encontrados por la IA. [] si no disponible."""
    current = provider()
    if current == "off" or not text or not text.strip():
        return []
    allowed_set = _allowed_types(allowed)
    if not allowed_set:
        return []
    limit = config.LOCAL_AI_MAX_CHARS if current == "local" else config.DEEPAI_MAX_CHARS
    seen: set[tuple[str, str]] = set()
    results: list[tuple[str, str]] = []
    for chunk in _chunks(text, limit):
        try:
            raw = _chat(chunk, allowed_set)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            continue
        except Exception:
            continue
        for type_value, value in _iter_json_items(raw):
            if allowed_set and type_value not in allowed_set:
                continue
            value = value.strip().strip("\"'`")
            if not value:
                continue
            key = (type_value, value.lower())
            if key in seen:
                continue
            seen.add(key)
            results.append((type_value, value))
    return results


def _bbox(words: list[Any]) -> dict:
    x0 = min(float(w.x) for w in words)
    y0 = min(float(w.y) for w in words)
    x1 = max(float(w.x) + float(w.w) for w in words)
    y1 = max(float(w.y) + float(w.h) for w in words)
    return {"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}


def _locate_words(words: list[Any], value: str) -> list[tuple[dict, int, int]]:
    value_tokens = [t for t in re.split(r"\s+", value) if t]
    normalized_value = [t for t in (_normalize_token(v) for v in value_tokens) if t]
    if not normalized_value:
        return []
    normalized_words = [_normalize_token(w.text) for w in words]
    occurrences: list[tuple[dict, int, int]] = []
    median_h = sorted(max(1.0, float(w.h)) for w in words)[len(words) // 2] if words else 10.0

    index = 0
    total = len(words)
    while index < total:
        if normalized_words[index] != normalized_value[0]:
            index += 1
            continue
        matched = [index]
        token_pos = 1
        cursor = index + 1
        last = index
        while token_pos < len(normalized_value) and cursor < total:
            if cursor - last > 24:
                break
            if normalized_words[cursor] == normalized_value[token_pos]:
                matched.append(cursor)
                last = cursor
                token_pos += 1
            cursor += 1
        if token_pos == len(normalized_value):
            selected = [words[m] for m in matched]
            top = min(float(w.y) for w in selected)
            bottom = max(float(w.y) + float(w.h) for w in selected)
            if bottom - top <= 5 * median_h:
                occurrences.append(
                    (
                        _bbox(selected),
                        min(int(w.start) for w in selected),
                        max(int(w.end) for w in selected),
                    )
                )
                index = matched[0] + 1
                continue
        index += 1
    return occurrences


def locate(result: Any, value: str) -> list[tuple[dict, int, int]]:
    """Ubica un valor de la IA en las palabras de la pagina. [] si no se halla."""
    words = list(getattr(result, "words", []) or [])
    if not words or not value:
        return []
    return _locate_words(words, value)
