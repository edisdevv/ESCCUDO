"""Detector geometrico de nombres en tablas/columnas.

El NER de spaCy falla cuando un documento tiene una tabla: el orden de lectura
por lineas mezcla las columnas y los nombres partidos en dos renglones
("Camila Andrea Rojas" + "Fuentes") quedan incompletos o se pierden. Este modulo
reconstruye la "columna de nombres" a partir de las coordenadas de las palabras
y devuelve el nombre completo (con sus dos apellidos) y su recuadro exacto.

Solo actua cuando detecta una columna con varios nombres repetidos, para no
marcar encabezados, direcciones ni texto corrido.
"""
from __future__ import annotations

import re
from typing import Any

_TOKEN_RE = re.compile(r"^[A-ZÁÉÍÓÚÑÜ][a-záéíóúñü]{1,}$")
_CAPS_RE = re.compile(r"^[A-ZÁÉÍÓÚÑÜ]{2,}$")

# Palabras que no forman parte de un nombre propio (encabezados de tabla,
# terminos medicos/contractuales, conectores de inicio de oracion).
_STOP = {
    "nombre", "completo", "nombres", "rut", "telefono", "telefonos", "correo",
    "correos", "direccion", "usuario", "usuarios", "contrasena", "password",
    "titular", "vence", "cvv", "cuenta", "monto", "fecha", "datos", "personales",
    "personales", "bancarios", "bancario", "credenciales", "tecnicos", "api", "key",
    "ip", "banco", "demo", "pruebas", "cliente", "clientes", "registro",
    "confidencial", "paciente", "diagnostico", "alergias", "prevision",
    "medicamentos", "transferencias", "contrato", "contratante", "arrendador",
    "arrendataria", "ficha", "seccion", "anexo", "tabla", "total",
    "en", "el", "la", "los", "las", "un", "una", "de", "del", "este", "esta",
    "estos", "estas", "para", "por", "con", "sin", "segun", "cualquier",
    "don", "dona", "sr", "sra", "srta", "doctor", "doctora", "estimado",
    "estimada", "atentamente", "saludos", "hola", "gracias", "buenos", "buenas",
}

# Palabras con las que suele empezar una direccion (nunca un nombre).
_ADDR_START = {
    "av", "avenida", "calle", "pasaje", "pje", "camino", "ruta", "villa",
    "poblacion", "condominio", "edificio", "block", "los", "las", "san", "santa",
}


def _clean(token: str) -> str:
    return token.strip(" \t\r\n,.;:()[]{}\"'`-")


def _is_name_token(token: str) -> bool:
    text = _clean(token)
    if len(text) < 2 or text.lower() in _STOP:
        return False
    return bool(_TOKEN_RE.match(text) or _CAPS_RE.match(text))


def _is_namelike(token: str) -> bool:
    text = _clean(token)
    if len(text) < 2 or text.lower() in _STOP or text.lower() in _ADDR_START:
        return False
    if any(ch.isdigit() for ch in text):
        return False
    return bool(_TOKEN_RE.match(text) or _CAPS_RE.match(text))


def _median(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    mid = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def _build_lines(words: list[Any]) -> list[dict]:
    lines: list[dict] = []
    for word in sorted(words, key=lambda w: (float(w.y), float(w.x))):
        height = max(1.0, float(word.h))
        base = float(word.y) + height
        best = None
        best_delta = None
        for line in lines:
            typical = line["height"]
            tolerance = max(4.0, 0.7 * min(height, typical))
            delta = abs(base - line["base"])
            if delta <= tolerance and (best_delta is None or delta < best_delta):
                best = line
                best_delta = delta
        if best is None:
            lines.append({"base": base, "height": height, "words": [word], "n": 1})
        else:
            best["words"].append(word)
            best["base"] = (best["base"] * best["n"] + base) / (best["n"] + 1)
            best["n"] += 1
            best["height"] = (best["height"] * (best["n"] - 1) + height) / best["n"]
    lines.sort(key=lambda line: line["base"])
    return lines


def _build_runs(lines: list[dict], gap_factor: float) -> list[dict]:
    runs: list[dict] = []
    for index, line in enumerate(lines):
        ordered = sorted(line["words"], key=lambda w: float(w.x))
        i = 0
        while i < len(ordered):
            if _is_name_token(ordered[i].text):
                j = i
                seq = []
                while j < len(ordered) and _is_namelike(ordered[j].text):
                    if seq:
                        prev = seq[-1]
                        gap = float(ordered[j].x) - (float(prev.x) + float(prev.w))
                        if gap > gap_factor * line["height"]:
                            break
                    seq.append(ordered[j])
                    j += 1
                if seq:
                    runs.append(
                        {
                            "line": index,
                            "x": float(seq[0].x),
                            "words": list(seq),
                        }
                    )
                    i = j
                    continue
            i += 1
    return runs


def _bbox(words: list[Any]) -> dict:
    x0 = min(float(w.x) for w in words)
    y0 = min(float(w.y) for w in words)
    x1 = max(float(w.x) + float(w.w) for w in words)
    y1 = max(float(w.y) + float(w.h) for w in words)
    return {"x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0}


def detect(result: Any) -> list[dict]:
    """Devuelve nombres completos detectados en una columna repetida.

    Cada resultado: {"type": "name", "value", "start", "end", "bbox"}.
    """
    words = list(getattr(result, "words", []) or [])
    if len(words) < 6:
        return []

    median_h = _median([max(1.0, float(w.h)) for w in words]) or 10.0
    gap_factor = 1.8
    lines = _build_lines(words)
    runs = _build_runs(lines, gap_factor)
    multi = [r for r in runs if len(r["words"]) >= 2]
    if not multi:
        return []

    tolerance = max(6.0, 0.6 * median_h)
    clusters: list[dict] = []
    for run in multi:
        for cluster in clusters:
            if abs(cluster["x"] - run["x"]) <= tolerance:
                cluster["runs"].append(run)
                cluster["x"] = sum(r["x"] for r in cluster["runs"]) / len(cluster["runs"])
                break
        else:
            clusters.append({"x": run["x"], "runs": [run]})
    clusters.sort(key=lambda c: -len(c["runs"]))

    if not clusters or len(clusters[0]["runs"]) < 3:
        return []

    band_x = clusters[0]["x"]
    by_line: dict[int, list[dict]] = {}
    for run in runs:
        by_line.setdefault(run["line"], []).append(run)

    findings: list[dict] = []
    used: set[int] = set()
    for run in clusters[0]["runs"]:
        if id(run) in used:
            continue
        current = {"line": run["line"], "words": list(run["words"])}
        used.add(id(run))
        next_line = run["line"] + 1
        guard = 0
        while next_line in by_line and guard < 3:
            guard += 1
            candidates = [
                cand
                for cand in by_line[next_line]
                if abs(cand["x"] - band_x) <= tolerance and id(cand) not in used
            ]
            if not candidates:
                break
            cand = candidates[0]
            current_bottom = max(float(w.y) + float(w.h) for w in current["words"])
            cand_top = min(float(w.y) for w in cand["words"])
            if 1 <= len(cand["words"]) <= 2 and cand_top - current_bottom <= 1.6 * median_h:
                current["words"].extend(cand["words"])
                used.add(id(cand))
                next_line = cand["line"] + 1
                continue
            break

        if len(current["words"]) < 2:
            continue
        finding_words = current["words"]
        value = " ".join(w.text for w in finding_words)
        findings.append(
            {
                "type": "name",
                "value": value,
                "start": min(int(w.start) for w in finding_words),
                "end": max(int(w.end) for w in finding_words),
                "bbox": _bbox(finding_words),
            }
        )
    return findings
