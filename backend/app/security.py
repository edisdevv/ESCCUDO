from __future__ import annotations

import io
import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image

from .ocr import ocr_image, prepare_image


@dataclass
class Indicator:
    title: str
    detail: str
    severity: str  # alta/media/baja/info
    weight: int


URL_RE = re.compile(r"""(?i)\b((?:https?://|www\.)[^\s<>"')]+)""")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@([A-Za-z0-9.\-]+\.[A-Za-z]{2,})")
IP_URL_RE = re.compile(r"""(?i)\bhttps?://(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?(?:/[^\s<>"']*)?""")
SHORTENERS = {"bit.ly", "tinyurl.com", "t.co", "goo.gl", "ow.ly", "is.gd", "buff.ly", "cutt.ly", "rb.gy", "rebrand.ly", "shorturl.at"}
SUSPICIOUS_TLDS = {".zip", ".mov", ".top", ".xyz", ".click", ".gq", ".tk", ".ml", ".cf", ".work", ".support", ".country", ".ru"}
DANGEROUS_EXT = {".exe", ".scr", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".jar", ".msi", ".hta", ".com", ".pif", ".lnk", ".reg"}
MACRO_EXT = {".docm", ".xlsm", ".pptm"}

BRANDS = [
    "paypal", "banco", "santander", "bci", "itau", "estado", "falabella", "scotiabank",
    "microsoft", "outlook", "office", "google", "gmail", "apple", "icloud", "netflix",
    "amazon", "mercadolibre", "correos", "afp", "sii", "claveunica",
]

URGENT_PHRASES = [
    "urgente", "inmediatamente", "de inmediato", "en las proximas 24 horas", "en las pr?ximas 24 horas",
    "ultima oportunidad", "?ltima oportunidad", "accion requerida", "acci?n requerida", "alerta de seguridad",
    "su cuenta sera suspendida", "su cuenta ser? suspendida", "cuenta suspendida", "cuenta bloqueada",
    "hemos bloqueado", "acceso limitado", "verifique su cuenta", "verifica tu cuenta", "confirme su identidad",
    "confirma tu identidad", "actualice sus datos", "actualiza tus datos", "evite la suspension",
    "evite la suspensi?n", "pago pendiente", "factura pendiente", "reembolso pendiente",
]
CRED_PHRASES = [
    "contrasena", "contrase?a", "clave", "password", "iniciar sesion", "iniciar sesi?n", "ingrese su clave",
    "ingresa tu clave", "datos bancarios", "numero de tarjeta", "n?mero de tarjeta", "codigo de verificacion",
    "c?digo de verificaci?n", "token", "pin", "credenciales",
]
THREAT_PHRASES = [
    "multa", "demanda", "consecuencias legales", "bloqueo permanente", "perdida de acceso", "p?rdida de acceso",
    "se eliminara", "se eliminar?", "cancelacion", "cancelaci?n",
]
GENERIC_GREETINGS = ["estimado usuario", "estimado cliente", "estimado/a", "dear user", "dear customer", "querido cliente"]


def _norm(text: str) -> str:
    import unicodedata
    t = text.lower()
    t = unicodedata.normalize("NFKD", t)
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    # Los saltos de linea (OCR de capturas) no deben romper la busqueda de frases
    t = re.sub(r"\s+", " ", t)
    return t


def _extract_urls(text: str) -> list[str]:
    urls = []
    for m in URL_RE.finditer(text or ""):
        u = m.group(1).rstrip(".,;:!?)")
        urls.append(u)
    # also catch bare domains-like patterns less aggressively
    return list(dict.fromkeys(urls))


def _domain(url: str) -> str:
    try:
        u = url if re.match(r"(?i)^https?://", url) else "http://" + url
        return (urlparse(u).hostname or "").lower()
    except Exception:
        return ""


def analyze_phishing_text(text: str) -> dict:
    raw = text or ""
    t = _norm(raw)
    indicators: list[Indicator] = []
    urls = _extract_urls(raw)

    # urgent / threat
    found_urgent = [p for p in URGENT_PHRASES if p in t]
    if found_urgent:
        indicators.append(Indicator(
            "Lenguaje urgente o de presi?n",
            f"Se encontraron frases t?picas de estafa: {', '.join(found_urgent[:4])}.",
            "alta", min(30, 10 + 5 * len(found_urgent))
        ))
    found_threat = [p for p in THREAT_PHRASES if p in t]
    if found_threat:
        indicators.append(Indicator(
            "Amenazas o consecuencias",
            f"El mensaje usa amenazas para presionar: {', '.join(found_threat[:3])}.",
            "alta", min(20, 8 + 4 * len(found_threat))
        ))

    # credentials
    found_cred = [p for p in CRED_PHRASES if p in t]
    if found_cred:
        indicators.append(Indicator(
            "Solicitud de datos sensibles",
            f"Pide credenciales o datos personales: {', '.join(found_cred[:4])}.",
            "alta", min(25, 10 + 5 * len(found_cred))
        ))

    # generic greeting
    found_greet = [p for p in GENERIC_GREETINGS if p in t]
    if found_greet:
        indicators.append(Indicator(
            "Saludo gen?rico",
            "Usa un saludo gen?rico (\"estimado usuario/cliente\"), com?n en correos masivos de phishing.",
            "media", 8
        ))

    # urls
    suspicious_urls = []
    for u in urls:
        dom = _domain(u)
        reasons = []
        if IP_URL_RE.search(u):
            reasons.append("usa una IP en vez de dominio")
        if dom.startswith("www."):
            dom2 = dom[4:]
        else:
            dom2 = dom
        if dom2 in SHORTENERS:
            reasons.append("acortador de URL")
        if any(dom2.endswith(tld) for tld in SUSPICIOUS_TLDS):
            reasons.append("dominio con TLD riesgoso")
        if dom.count(".") >= 3:
            reasons.append("demasiados subdominios")
        if "xn--" in dom:
            reasons.append("dominio punycode (posible suplantaci?n)")
        if u.lower().startswith("http://"):
            reasons.append("no usa HTTPS")
        if "@" in u.split("/")[2] if "//" in u else False:
            reasons.append("contiene @ en la URL")
        if reasons:
            suspicious_urls.append({"url": u, "reasons": reasons})
    if suspicious_urls:
        indicators.append(Indicator(
            "Enlaces sospechosos",
            f"Se detectaron {len(suspicious_urls)} enlace(s) con se?ales de riesgo: " + "; ".join([s["url"] + " (" + ", ".join(s["reasons"]) + ")" for s in suspicious_urls[:3]]),
            "alta", min(35, 15 + 10 * len(suspicious_urls))
        ))
    elif urls:
        indicators.append(Indicator(
            "Enlaces encontrados",
            f"Se encontraron {len(urls)} enlace(s). Revisa que el dominio real coincida con el remitente.",
            "info", 3
        ))

    # brand mismatch
    found_brands = [b for b in BRANDS if b in t]
    if found_brands and urls:
        # if brand mentioned but no url domain contains brand
        brand_domains = set(found_brands)
        mismatched = []
        for u in urls:
            dom = _domain(u)
            if dom and not any(b in dom for b in brand_domains):
                mismatched.append(u)
        if mismatched and len(mismatched) == len(urls):
            indicators.append(Indicator(
                "Posible suplantaci?n de marca",
                f"El texto menciona {', '.join(found_brands[:3])}, pero los enlaces no apuntan a sus dominios oficiales.",
                "alta", 20
            ))

    # reply-to / sender hints
    sender_emails = EMAIL_RE.findall(raw)
    if sender_emails:
        freemail = {"gmail.com","hotmail.com","outlook.com","yahoo.com","live.com"}
        if found_brands and any(d.lower() in freemail for d in sender_emails):
            indicators.append(Indicator(
                "Remitente no corporativo",
                "Se menciona una marca conocida pero el correo parece venir de un dominio gratuito.",
                "media", 12
            ))

    # attachment pressure
    if any(x in t for x in ["adjunto", "attachment", "abrir el archivo", "habilitar macros", "enable macros", "descargar archivo"]):
        indicators.append(Indicator(
            "Presi?n para abrir adjunto/descarga",
            "El mensaje invita a abrir un adjunto o habilitar contenido, una t?ctica com?n de malware/phishing.",
            "media", 12
        ))

    score = min(100, sum(i.weight for i in indicators))
    if score >= 60:
        verdict = "Alto riesgo de phishing"
        verdict_level = "danger"
    elif score >= 25:
        verdict = "Sospechoso"
        verdict_level = "warn"
    else:
        verdict = "Bajo riesgo aparente"
        verdict_level = "safe"

    tips = []
    if score >= 25:
        tips = [
            "No hagas clic en enlaces ni descargues adjuntos.",
            "Verifica el remitente por un canal oficial (no respondiendo el correo).",
            "Ingresa al sitio escribiendo la direcci?n oficial manualmente.",
        ]
    else:
        tips = ["Aun as? verifica el remitente y los enlaces antes de actuar."]

    return {
        "verdict": verdict,
        "verdict_level": verdict_level,
        "score": score,
        "indicators": [{"title": i.title, "detail": i.detail, "severity": i.severity} for i in indicators],
        "urls": urls,
        "tips": tips,
        "text_excerpt": raw[:1200],
    }


def analyze_file_risk(filename: str, data: bytes) -> dict:
    name = filename or "archivo"
    lower = name.lower()
    suffix = Path(lower).suffix
    indicators: list[Indicator] = []
    size = len(data)

    # EICAR
    if b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE" in data:
        indicators.append(Indicator("Firma de prueba EICAR detectada", "El archivo contiene la cadena de prueba EICAR. Esto confirma la detecci?n, pero EICAR no es un virus real.", "alta", 100))

    # double extension
    parts = Path(lower).name.split(".")
    if len(parts) >= 3:
        last = "." + parts[-1]
        prev = "." + parts[-2]
        if last in DANGEROUS_EXT or prev in DANGEROUS_EXT:
            indicators.append(Indicator("Doble extensi?n sospechosa", f"El nombre '{name}' usa doble extensi?n, una t?ctica para disfrazar ejecutables.", "alta", 35))

    if suffix in DANGEROUS_EXT:
        indicators.append(Indicator("Tipo de archivo ejecutable/peligroso", f"La extensi?n {suffix} puede ejecutar c?digo en el sistema.", "alta", 40))

    if suffix in MACRO_EXT:
        indicators.append(Indicator("Documento con macros", f"La extensi?n {suffix} indica un documento con macros, que puede contener c?digo malicioso.", "media", 20))

    # PDF checks
    if suffix == ".pdf" or data[:4] == b"%PDF":
        pdf_s = data[:2000000].lower()
        risky_pdf = []
        for token, label in [(b"/javascript", "JavaScript embebido"), (b"/js", "JavaScript"), (b"/openaction", "acci?n autom?tica al abrir"), (b"/aa", "acci?n autom?tica"), (b"/launch", "lanzamiento de acci?n externa"), (b"/embeddedfile", "archivo embebido"), (b"/richmedia", "contenido rich media")]:
            if token in pdf_s:
                risky_pdf.append(label)
        if risky_pdf:
            indicators.append(Indicator("PDF con elementos activos", "Se encontraron elementos potencialmente riesgosos: " + ", ".join(risky_pdf) + ".", "alta" if "/javascript" in " ".join(risky_pdf).lower() or "acci?n autom?tica" in " ".join(risky_pdf).lower() else "media", 30 if len(risky_pdf) > 1 else 20))
        if b"%pdf" in pdf_s and pdf_s.count(b"%%eof") == 0 and size > 1000:
            indicators.append(Indicator("Estructura PDF inusual", "El PDF no presenta marcadores EOF esperados; podr?a estar malformado.", "baja", 5))

    # Office OOXML macro
    if suffix in {".docx", ".xlsx", ".pptx", ".docm", ".xlsm", ".pptm", ".zip"} and data[:2] == b"PK":
        if b"vbaProject.bin" in data[:5000000] or b"word/vbaProject" in data.lower()[:5000000]:
            indicators.append(Indicator("Macros VBA detectadas", "El documento contiene un proyecto VBA (macros), que puede ejecutar c?digo.", "alta", 35))

    # OLE legacy office
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        indicators.append(Indicator("Documento Office antiguo (OLE)", "Formato OLE legado; estos archivos pueden contener macros maliciosas.", "media", 15))
        if b"VBA" in data[:2000000] or b"Macro" in data[:2000000]:
            indicators.append(Indicator("Indicadores de macros en OLE", "Se encontraron indicios de macros/VBA dentro del archivo.", "alta", 30))

    # HTML
    if suffix in {".html", ".htm"} or (b"<html" in data[:5000].lower()):
        html = data[:200000].decode("utf-8", errors="ignore").lower()
        html_flags = []
        if "<script" in html: html_flags.append("scripts")
        if "document.write" in html or "atob(" in html or "unescape(" in html: html_flags.append("ofuscaci?n JS")
        if "<form" in html: html_flags.append("formulario")
        if "password" in html and "<form" in html: html_flags.append("formulario de contrase?a")
        if html_flags:
            sev = "alta" if "formulario de contrase?a" in html_flags or "ofuscaci?n JS" in html_flags else "media"
            indicators.append(Indicator("HTML con contenido activo", "Contiene: " + ", ".join(html_flags) + ".", sev, 25 if sev == "alta" else 12))

    # strings: powershell / cmd
    sample = data[:300000].lower()
    sus_strings = []
    for token, label in [(b"powershell", "PowerShell"), (b"cmd.exe", "cmd.exe"), (b"frombase64string", "Base64 decode"), (b"invoke-expression", "Invoke-Expression"), (b"wscript.shell", "WScript.Shell"), (b"rundll32", "rundll32")]:
        if token in sample:
            sus_strings.append(label)
    if sus_strings:
        indicators.append(Indicator("Cadenas de ejecuci?n sospechosas", "Se encontraron cadenas asociadas a ejecuci?n: " + ", ".join(sus_strings) + ".", "alta", 30))

    score = min(100, sum(i.weight for i in indicators))
    if score >= 60:
        verdict = "Alto riesgo"
        verdict_level = "danger"
    elif score >= 25:
        verdict = "Sospechoso"
        verdict_level = "warn"
    else:
        verdict = "Sin se?ales claras de malware"
        verdict_level = "safe"

    return {
        "verdict": verdict,
        "verdict_level": verdict_level,
        "score": score,
        "filename": name,
        "size": size,
        "indicators": [{"title": i.title, "detail": i.detail, "severity": i.severity} for i in indicators],
        "tips": [
            "Este an?lisis es heur?stico/local y no reemplaza un antivirus.",
            "Si no conf?as en el origen, no abras el archivo y anal?zalo con tu antivirus o un servicio como VirusTotal.",
        ],
    }


def analyze_image_bytes_for_phishing(data: bytes) -> dict:
    # OCR the image then run phishing text analysis
    try:
        image = prepare_image(Image.open(io.BytesIO(data)))
    except Exception:
        return {"verdict":"No se pudo analizar","verdict_level":"warn","score":0,"indicators":[{"title":"Imagen no legible","detail":"No se pudo abrir la imagen para OCR.","severity":"media"}],"urls":[],"tips":[],"text_excerpt":""}
    ocr = ocr_image(image)
    result = analyze_phishing_text(ocr.text)
    result["extracted_text"] = ocr.text
    return result
