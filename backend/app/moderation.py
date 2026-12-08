from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass


@dataclass
class ModMatch:
    type: str
    value: str
    start: int
    end: int
    reason: str
    severity: str
    label: str


def _normalize(text: str) -> str:
    # lowercase and strip accents for matching, keep length aligned? no - we'll match on normalized
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


# Word lists (Spanish + English). Kept focused on clearly inappropriate terms.
# Categories: sexual, insult/profanity, hate/slur, violence/threat
_SEXUAL = [
    "porno", "pornografia", "pornográfico", "pornografico", "xxx", "desnudo", "desnuda",
    "nude", "nudes", "sexo", "sexual", "erotico", "erótica", "erotica", "masturbar",
    "masturbacion", "masturbación", "pene", "vagina", "tetas", "culo", "verga", "polla",
    "coño", "cono", "puta", "puto", "prostituta", "prostitucion", "prostitución",
    "follar", "chingar", "coger", "felacion", "felación", "oral sex", "blowjob",
    "handjob", "cum", "semen", "orgasmo", "dick", "pussy", "cock", "boobs", "asshole",
    "fucking", "fuck", "mierda sexual", "nalgas", "pajero", "paja",
]

_INSULT = [
    "idiota", "imbecil", "imbécil", "estupido", "estúpido", "pendejo", "pendeja",
    "cabron", "cabrón", "cabrona", "gilipollas", "huevon", "huevón", "weon", "weón",
    "ctm", "conchetumare", "concha tu madre", "hijo de puta", "hdp", "maricon", "maricón",
    "marica", "mierda", "carajo", "joder", "cojudo", "boludo", "pelotudo",
    "bastard", "bitch", "asshole", "motherfucker", "stfu", "retard", "retarded",
    "dumbass", "shit", "bullshit",
]

_HATE = [
    "nazi", "neonazi", "supremacista", "kkk", "fag", "faggot", "nigger", "nigga",
    "tranny", "subnormal", "mongolico", "mongólico", "retrasado mental",
]

_VIOLENCE = [
    "matar", "matate", "mátate", "suicidate", "suicídate", "te voy a matar",
    "te matare", "te mataré", "quiero matarte", "voy a matarte", "asesinar", "asesinato",
    "violacion", "violación", "violar", "abusar", "abuso sexual", "secuestrar",
    "bomba", "explosivo", "disparar", "apuñalar", "apunalar", "degollar",
    "kill you", "kill yourself", "kys", "rape", "bomb", "shoot you", "stab",
]

# Build patterns. For multi-word phrases use direct regex; for single words use word boundaries.
def _build_patterns(words: list[str], category: str) -> list[tuple[re.Pattern, str]]:
    patterns = []
    for w in words:
        wn = _normalize(w.strip())
        if not wn:
            continue
        if " " in wn:
            # phrase: allow flexible whitespace
            parts = [re.escape(p) for p in wn.split()]
            pat = re.compile(r"(?<!\w)" + r"\s+".join(parts) + r"(?!\w)", re.IGNORECASE)
        else:
            pat = re.compile(r"(?<!\w)" + re.escape(wn) + r"(?!\w)", re.IGNORECASE)
        patterns.append((pat, category))
    return patterns

_CATEGORY_META = {
    "sexual": ("Contenido sexual", "alta", "Contiene lenguaje o referencia sexual explícita que puede ser inapropiado para compartir en contextos laborales, educativos o públicos."),
    "insult": ("Lenguaje ofensivo", "media", "Contiene insultos o lenguaje agresivo que puede resultar ofensivo, dañino o inapropiado en una conversación."),
    "hate": ("Discurso de odio", "alta", "Contiene términos discriminatorios o de odio dirigidos a personas o grupos, lo cual es inapropiado y puede ser dañino."),
    "violence": ("Amenaza/violencia", "alta", "Contiene amenazas, incitación a la violencia o referencias a daño físico, lo cual es grave e inapropiado."),
}

_PATTERNS: list[tuple[re.Pattern, str]] = []
for _w, _cat in [( _SEXUAL, "sexual"), (_INSULT, "insult"), (_HATE, "hate"), (_VIOLENCE, "violence")]:
    _PATTERNS.extend(_build_patterns(_w, _cat))

# also catch obfuscated common forms like p*u*t*a, m.i.e.r.d.a
_OBFUSC_RE = re.compile(r"(?<!\w)(?:p[\W_]*u[\W_]*t[\W_]*[ao]|m[\W_]*i[\W_]*e[\W_]*r[\W_]*d[\W_]*a|c[\W_]*u[\W_]*l[\W_]*o)(?!\w)", re.IGNORECASE)


def detect_inappropriate_text(text: str) -> list[ModMatch]:
    if not text:
        return []
    norm = _normalize(text)
    # We need to map matches in normalized text back to original indices.
    # Build index map: normalized index -> original index
    norm_chars = []
    index_map = []  # index in norm_chars -> index in original
    for i, ch in enumerate(text.lower()):
        nfkd = unicodedata.normalize("NFKD", ch)
        for c in nfkd:
            if not unicodedata.combining(c):
                norm_chars.append(c)
                index_map.append(i)
    norm_text = "".join(norm_chars)

    found: list[ModMatch] = []
    seen_spans: set[tuple[int,int]] = set()

    def add(start_n: int, end_n: int, category: str, value: str):
        if start_n < 0 or end_n > len(index_map) or start_n >= end_n:
            return
        orig_start = index_map[start_n]
        orig_end = index_map[end_n - 1] + 1
        key = (orig_start, orig_end)
        if key in seen_spans:
            return
        seen_spans.add(key)
        label, severity, reason = _CATEGORY_META[category]
        found.append(ModMatch(
            type=f"inappropriate_{category}",
            value=text[orig_start:orig_end],
            start=orig_start,
            end=orig_end,
            reason=reason,
            severity=severity,
            label=label,
        ))

    for pat, cat in _PATTERNS:
        for m in pat.finditer(norm_text):
            add(m.start(), m.end(), cat, m.group(0))

    # obfuscated on original-lowercased (approximate) - map via scanning
    for m in _OBFUSC_RE.finditer(norm_text):
        add(m.start(), m.end(), "insult", m.group(0))

    # resolve overlaps keeping higher severity/longer
    sev_rank = {"alta": 3, "media": 2, "baja": 1}
    found.sort(key=lambda x: (-sev_rank.get(x.severity,0), -(x.end-x.start), x.start))
    accepted: list[ModMatch] = []
    for cand in found:
        if all(cand.end <= e.start or cand.start >= e.end for e in accepted):
            accepted.append(cand)
    accepted.sort(key=lambda x: x.start)
    return accepted


# ---- Image moderation (local, optional) ----
_NSFW_LABELS = {
    "FEMALE_GENITALIA_EXPOSED": ("Contenido sexual explícito", "alta", "Se detectó posible desnudez/ contenido sexual explícito en la imagen."),
    "MALE_GENITALIA_EXPOSED": ("Contenido sexual explícito", "alta", "Se detectó posible desnudez/ contenido sexual explícito en la imagen."),
    "FEMALE_BREAST_EXPOSED": ("Desnudez", "alta", "Se detectó posible desnudez en la imagen."),
    "BUTTOCKS_EXPOSED": ("Desnudez", "alta", "Se detectó posible desnudez en la imagen."),
    "ANUS_EXPOSED": ("Contenido sexual explícito", "alta", "Se detectó posible contenido sexual explícito en la imagen."),
}


def detect_inappropriate_image(image_path: str) -> list[dict]:
    """Returns list of dicts with bbox/label/severity/reason/score. Empty if clean or detector unavailable."""
    try:
        from nudenet import NudeDetector  # type: ignore
    except Exception:
        return []
    try:
        detector = NudeDetector()
        detections = detector.detect(image_path)
    except Exception:
        return []
    results = []
    for det in detections:
        cls = det.get("class")
        score = float(det.get("score", 0))
        if cls not in _NSFW_LABELS or score < 0.45:
            continue
        label, severity, reason = _NSFW_LABELS[cls]
        box = det.get("box") or []
        bbox = None
        if len(box) == 4:
            x, y, w, h = box
            bbox = {"x": float(x), "y": float(y), "w": float(w), "h": float(h)}
        results.append({
            "type": "inappropriate_image",
            "label": label,
            "severity": severity,
            "reason": reason,
            "value": f"{label.lower()} ({int(score*100)}%)",
            "bbox": bbox,
            "score": score,
        })
    return results
