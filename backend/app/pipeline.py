from __future__ import annotations

import io
import json
import time
import uuid
from pathlib import Path
from typing import Optional

import pymupdf as fitz
from PIL import Image

from . import ai, config, layout
from .detectors import detect, finding_meta
from .moderation import detect_inappropriate_text, detect_inappropriate_image
from .ocr import assemble, bbox_for_span, ocr_image, prepare_image
from .redact import apply_redactions, images_to_pdf, redact_text

DEFAULT_OPTIONS = {
    "name": True,
    "rut": True,
    "email": True,
    "phone": True,
    "card": True,
    "address": True,
    "ip": True,
    "secret": True,
    "inappropriate_text": True,
    "inappropriate_image": True,
    "ai_scan": True,
}

SENSITIVE_OPTION_MAP = {
    "name": "name",
    "rut": "rut",
    "email": "email",
    "phone": "phone",
    "card": "card",
    "address": "address",
    "ip": "ip",
    "secret": "secret",
}


class ProcessingError(Exception):
    pass


def normalize_options(options: str | dict | None) -> dict:
    opts = dict(DEFAULT_OPTIONS)
    raw = options
    if isinstance(options, str):
        try:
            raw = json.loads(options) if options.strip() else {}
        except Exception:
            raw = {}
    if isinstance(raw, dict):
        for k in DEFAULT_OPTIONS:
            if k in raw:
                opts[k] = bool(raw[k])
    return opts


def _enabled_sensitive(options: dict) -> set[str]:
    enabled = set()
    for k, v in SENSITIVE_OPTION_MAP.items():
        if options.get(k, True):
            enabled.add(v)
    return enabled


def _new_doc_dir() -> tuple[str, Path]:
    doc_id = uuid.uuid4().hex
    doc_dir = config.STORAGE_DIR / doc_id
    doc_dir.mkdir(parents=True, exist_ok=True)
    return doc_id, doc_dir


def _write_meta(doc_dir: Path, meta: dict) -> None:
    (doc_dir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")


def load_meta(doc_id: str) -> dict:
    if not doc_id.isalnum():
        raise ProcessingError("Identificador inválido")
    doc_dir = config.STORAGE_DIR / doc_id
    meta_path = doc_dir / "meta.json"
    if not meta_path.exists():
        raise ProcessingError("El documento ya no está disponible. Vuelve a escanearlo.")
    return json.loads(meta_path.read_text(encoding="utf-8"))


def _public_view(meta: dict) -> dict:
    by_type: dict[str, int] = {}
    by_category: dict[str, int] = {}
    for finding in meta["findings"]:
        label = finding.get("label") or finding.get("type") or "Hallazgo"
        by_type[label] = by_type.get(label, 0) + 1
        cat = finding.get("category") or "sensitive"
        by_category[cat] = by_category.get(cat, 0) + 1
    notices = list(meta.get("notices") or [])
    opts = meta.get("options") or {}
    if meta.get("kind") in ("image", "pdf") and opts.get("inappropriate_image", True) and not meta.get("image_moderation_available", False):
        notices.append("La deteccion de imagenes inapropiadas no esta disponible en este entorno (instala nudenet).")
    if opts.get("ai_scan", True) and not ai.available():
        if config.AI_ENABLED:
            notices.append(
                "El escaneo con IA no esta disponible en este equipo; se uso solo deteccion local. "
                "Ejecuta run.ps1 para descargar/iniciar la IA local."
            )
        else:
            notices.append("El escaneo con IA esta desactivado (ESCCUDO_AI=0). Se uso deteccion local.")
    # de-dup notices preserving order
    seen = set()
    notices2 = []
    for n in notices:
        if n not in seen:
            notices2.append(n); seen.add(n)
    return {
        "document_id": meta["document_id"],
        "kind": meta["kind"],
        "filename": meta["filename"],
        "pdf_mode": meta.get("pdf_mode"),
        "text": meta.get("text", ""),
        "pages": [
            {"index": p["index"], "width": p["width"], "height": p["height"]}
            for p in meta["pages"]
        ],
        "findings": [
            {key: value for key, value in finding.items() if key != "rect_pt"}
            for finding in meta["findings"]
        ],
        "summary": {
            "total_findings": len(meta["findings"]),
            "by_type": by_type,
            "by_category": by_category,
        },
        "notices": notices2,
        "image_moderation_available": meta.get("image_moderation_available", False),
    }




def _sensitive_finding(type_: str, value: str, page_index: int, bbox, start, end, source: Optional[str] = None) -> dict:
    meta = finding_meta(type_)
    finding = {
        "id": "",
        "type": type_,
        "label": meta["label"],
        "severity": meta["severity"],
        "reason": meta["reason"],
        "value": value,
        "page": page_index,
        "bbox": bbox,
        "start": start,
        "end": end,
        "category": "sensitive",
    }
    if source:
        finding["source"] = source
    return finding


def _bbox_overlaps(a: Optional[dict], b: Optional[dict]) -> bool:
    if not a or not b:
        return False
    ax2 = a["x"] + a["w"]
    ay2 = a["y"] + a["h"]
    bx2 = b["x"] + b["w"]
    by2 = b["y"] + b["h"]
    ix = max(0.0, min(ax2, bx2) - max(a["x"], b["x"]))
    iy = max(0.0, min(ay2, by2) - max(a["y"], b["y"]))
    intersection = ix * iy
    if intersection <= 0:
        return False
    smaller = min(a["w"] * a["h"], b["w"] * b["h"]) or 1.0
    return intersection >= 0.5 * smaller


def _spans_overlap(a: dict, b: dict) -> bool:
    sa, ea = a.get("start"), a.get("end")
    sb, eb = b.get("start"), b.get("end")
    if None in (sa, ea, sb, eb):
        return False
    return sa < eb and sb < ea


def _dedupe_names(findings: list[dict]) -> list[dict]:
    names = [f for f in findings if f.get("type") == "name"]
    if len(names) < 2:
        return findings

    def span(f: dict) -> int:
        start, end = f.get("start"), f.get("end")
        if start is None or end is None:
            return 0
        return max(0, end - start)

    keep: list[dict] = []
    for finding in findings:
        if finding.get("type") != "name":
            keep.append(finding)
            continue
        dominated = False
        for other in names:
            if other is finding:
                continue
            if finding.get("bbox") and other.get("bbox"):
                overlaps = _bbox_overlaps(other["bbox"], finding["bbox"])
            else:
                overlaps = _spans_overlap(other, finding)
            if not overlaps:
                continue
            if span(other) > span(finding) or (
                span(other) == span(finding) and names.index(other) < names.index(finding)
            ):
                dominated = True
                break
        if not dominated:
            keep.append(finding)
    return keep


def _locate_in_text(text: str, value: str) -> list[tuple]:
    if not text or not value:
        return []
    found: list[tuple] = []
    needle = value.strip()
    if not needle:
        return []
    lowered = text.lower()
    target = needle.lower()
    start = 0
    while True:
        pos = lowered.find(target, start)
        if pos < 0:
            break
        found.append((None, pos, pos + len(needle)))
        start = pos + max(1, len(needle))
    return found


def _build_findings(ocr_result, page_index: int, start_id: int = 0, options: Optional[dict] = None) -> list[dict]:
    opts = options or DEFAULT_OPTIONS
    enabled = _enabled_sensitive(opts)
    findings: list[dict] = []

    # 1) Deteccion local por reglas + NER
    for match in detect(ocr_result.text):
        if match.type not in enabled:
            continue
        findings.append(
            _sensitive_finding(
                match.type,
                match.value,
                page_index,
                bbox_for_span(ocr_result, match.start, match.end),
                match.start,
                match.end,
            )
        )

    # 2) Nombres en tablas/columnas (resuelve nombres partidos en dos renglones)
    if "name" in enabled:
        try:
            for candidate in layout.detect(ocr_result):
                findings.append(
                    _sensitive_finding(
                        "name",
                        candidate["value"],
                        page_index,
                        candidate["bbox"],
                        candidate["start"],
                        candidate["end"],
                        source="layout",
                    )
                )
        except Exception:
            pass

    # 3) Moderacion de texto
    if opts.get("inappropriate_text", True):
        for match in detect_inappropriate_text(ocr_result.text):
            findings.append(
                {
                    "id": "",
                    "type": match.type,
                    "label": match.label,
                    "severity": match.severity,
                    "reason": match.reason,
                    "value": match.value,
                    "page": page_index,
                    "bbox": bbox_for_span(ocr_result, match.start, match.end),
                    "start": match.start,
                    "end": match.end,
                    "category": "moderation",
                }
            )

    # 4) Escaneo con IA (DeepAI) sobre el texto completo de la pagina
    if opts.get("ai_scan", True) and enabled and ai.available():
        try:
            for type_value, value in ai.detect_values(ocr_result.text, enabled):
                if type_value not in enabled:
                    continue
                locations = ai.locate(ocr_result, value)
                if not locations and not getattr(ocr_result, "words", None):
                    locations = _locate_in_text(ocr_result.text, value)
                for bbox, start, end in locations:
                    findings.append(
                        _sensitive_finding(
                            type_value,
                            value,
                            page_index,
                            bbox,
                            start,
                            end,
                            source="ai",
                        )
                    )
        except Exception:
            pass

    findings = _dedupe_names(findings)
    for offset, finding in enumerate(findings):
        finding["id"] = f"f{start_id + offset}"
    return findings


def _append_image_moderation(findings: list[dict], image_path: Path, page_index: int, page_w: int, page_h: int, options: Optional[dict] = None) -> bool:
    """Append image moderation findings. Returns True if detector was available."""
    opts = options or DEFAULT_OPTIONS
    if not opts.get("inappropriate_image", True):
        # still report availability best-effort
        try:
            import nudenet  # type: ignore  # noqa: F401
            return True
        except Exception:
            return False
    dets = detect_inappropriate_image(str(image_path))
    # detect_inappropriate_image returns [] when unavailable OR when clean; distinguish by trying import
    try:
        import nudenet  # type: ignore  # noqa: F401
        available = True
    except Exception:
        available = False
    next_id = max((int(f["id"][1:]) for f in findings if f.get("id", "").startswith("f")), default=-1) + 1
    for det in dets:
        bbox = det.get("bbox")
        # clamp bbox to image bounds
        if bbox:
            x = max(0, min(page_w, bbox["x"]))
            y = max(0, min(page_h, bbox["y"]))
            w = max(0, min(page_w - x, bbox["w"]))
            h = max(0, min(page_h - y, bbox["h"]))
            bbox = {"x": x, "y": y, "w": w, "h": h}
        findings.append({
            "id": f"f{next_id}",
            "type": det["type"],
            "label": det["label"],
            "severity": det["severity"],
            "reason": det["reason"],
            "value": det["value"],
            "page": page_index,
            "bbox": bbox,
            "start": None,
            "end": None,
            "category": "moderation",
            "score": det.get("score"),
        })
        next_id += 1
    return available


def scan_text(text: str, options: str | None = None) -> dict:
    opts = normalize_options(options)
    doc_id, doc_dir = _new_doc_dir()
    findings = _build_findings(ocr_result=_TextOcr(text), page_index=0, options=opts)
    for finding in findings:
        finding["bbox"] = None
    meta = {
        "document_id": doc_id,
        "kind": "text",
        "filename": "texto.txt",
        "text": text,
        "pages": [],
        "findings": findings,
        "image_moderation_available": False,
        "options": opts,
    }
    _write_meta(doc_dir, meta)
    return _public_view(meta)


def scan_image(data: bytes, filename: str, options: str | None = None) -> dict:
    opts = normalize_options(options)
    try:
        image = prepare_image(Image.open(io.BytesIO(data)))
    except Exception as exc:  # noqa: BLE001
        raise ProcessingError("No se pudo abrir la imagen.") from exc

    doc_id, doc_dir = _new_doc_dir()
    png_name = "page_0.png"
    png_path = doc_dir / png_name
    image.save(png_path)
    ocr_result = ocr_image(image)
    findings = _build_findings(ocr_result, page_index=0, options=opts)
    img_mod_available = _append_image_moderation(findings, png_path, 0, image.width, image.height, options=opts)
    meta = {
        "document_id": doc_id,
        "kind": "image",
        "filename": filename or "imagen.png",
        "pages": [
            {"index": 0, "width": image.width, "height": image.height, "png": png_name}
        ],
        "findings": findings,
        "image_moderation_available": img_mod_available,
        "options": opts,
    }
    _write_meta(doc_dir, meta)
    return _public_view(meta)


def scan_pdf(data: bytes, filename: str, options: str | None = None) -> dict:
    opts = normalize_options(options)
    try:
        document = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001
        raise ProcessingError("No se pudo abrir el PDF.") from exc

    if document.page_count == 0:
        raise ProcessingError("El PDF no tiene páginas.")

    page_count = document.page_count
    page_words = [document.load_page(i).get_text("words") for i in range(page_count)]
    text_mode = all(len(words) >= 3 for words in page_words)

    doc_id, doc_dir = _new_doc_dir()
    if text_mode:
        (doc_dir / "source.pdf").write_bytes(data)

    pages = []
    findings: list[dict] = []
    new_id = 0
    img_mod_available = False
    for index in range(page_count):
        page = document.load_page(index)
        pixmap = page.get_pixmap(dpi=config.PDF_DPI)
        image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
        png_name = f"page_{index}.png"
        png_path = doc_dir / png_name
        image.save(png_path)

        if text_mode:
            rect = page.rect
            sx = image.width / rect.width if rect.width else 1.0
            sy = image.height / rect.height if rect.height else 1.0
            tokens = [
                {"text": w[4], "x": w[0], "y": w[1], "w": w[2] - w[0], "h": w[3] - w[1]}
                for w in page_words[index]
            ]
            layout = assemble(tokens)
            page_findings = _build_findings(layout, page_index=index, options=opts)
            for finding in page_findings:
                finding["rect_pt"] = dict(finding["bbox"]) if finding["bbox"] else None
                if finding["bbox"]:
                    box = finding["bbox"]
                    finding["bbox"] = {
                        "x": box["x"] * sx,
                        "y": box["y"] * sy,
                        "w": box["w"] * sx,
                        "h": box["h"] * sy,
                    }
        else:
            layout = ocr_image(image)
            page_findings = _build_findings(layout, page_index=index, options=opts)

        # image moderation on the rendered page
        before = len(page_findings)
        avail = _append_image_moderation(page_findings, png_path, index, image.width, image.height, options=opts)
        img_mod_available = img_mod_available or avail

        for finding in page_findings:
            finding["id"] = f"f{new_id}"
            new_id += 1
            findings.append(finding)
        pages.append(
            {"index": index, "width": image.width, "height": image.height, "png": png_name}
        )
    document.close()

    meta = {
        "document_id": doc_id,
        "kind": "pdf",
        "filename": filename or "documento.pdf",
        "pdf_mode": "text" if text_mode else "raster",
        "pages": pages,
        "findings": findings,
        "image_moderation_available": img_mod_available,
        "options": opts,
    }
    _write_meta(doc_dir, meta)
    return _public_view(meta)


def page_path(doc_id: str, index: int) -> Path:
    meta = load_meta(doc_id)
    for page in meta["pages"]:
        if page["index"] == index:
            return config.STORAGE_DIR / doc_id / page["png"]
    raise ProcessingError("Página no encontrada")


def _selected_findings(meta: dict, selected_ids: list[str]) -> list[dict]:
    if not selected_ids:
        return []
    wanted = set(selected_ids)
    return [f for f in meta["findings"] if f["id"] in wanted]


def _download_name(filename: str, suffix: str, new_ext: Optional[str] = None) -> str:
    path = Path(filename or "documento")
    stem = path.stem or "documento"
    ext = new_ext if new_ext is not None else path.suffix
    return f"{stem}{suffix}{ext}"


def _redact_pdf_text(meta: dict, findings: list[dict], doc_dir: Path) -> dict:
    source = doc_dir / "source.pdf"
    if not source.exists():
        raise ProcessingError("No se encontró el PDF original. Vuelve a escanearlo.")
    document = fitz.open(str(source))
    rects_by_page: dict[int, list[dict]] = {}
    for finding in findings:
        rect_pt = finding.get("rect_pt")
        if rect_pt:
            rects_by_page.setdefault(finding["page"], []).append(rect_pt)
    for page in document:
        for rect_pt in rects_by_page.get(page.number, []):
            rect = fitz.Rect(
                rect_pt["x"] - 1,
                rect_pt["y"] - 1,
                rect_pt["x"] + rect_pt["w"] + 1,
                rect_pt["y"] + rect_pt["h"] + 1,
            )
            page.add_redact_annot(rect, fill=(0, 0, 0))
        page.apply_redactions()
    output = doc_dir / "redacted.pdf"
    document.save(str(output))
    document.close()
    return {
        "bytes": output.read_bytes(),
        "filename": _download_name(meta["filename"], "_censurado", ".pdf"),
        "media_type": "application/pdf",
    }


def redact(doc_id: str, selected_ids: list[str], style: str) -> dict:
    meta = load_meta(doc_id)
    findings = _selected_findings(meta, selected_ids)
    if style not in ("black", "pixelate"):
        style = "black"
    doc_dir = config.STORAGE_DIR / doc_id

    # For text-mode PDF: apply real redaction for text-based findings that have rect_pt,
    # but also handle image-moderation findings (which have bbox in image coords, not rect_pt)
    # by falling back to raster path if any selected finding lacks rect_pt but has bbox.
    if meta["kind"] == "pdf" and meta.get("pdf_mode") == "text":
        has_image_only = any(f.get("bbox") and not f.get("rect_pt") for f in findings)
        # pixelate style needs raster output; real text redaction is only black-box
        if not has_image_only and style != "pixelate":
            return _redact_pdf_text(meta, findings, doc_dir)
        # mixed or pixelate: rasterize path
        # fall through to raster handling below

    if meta["kind"] == "text":
        new_text = redact_text(meta.get("text", ""), findings)
        return {
            "bytes": new_text.encode("utf-8"),
            "filename": _download_name(meta["filename"], "_censurado", ".txt"),
            "media_type": "text/plain; charset=utf-8",
        }

    redacted_paths: list[str] = []
    for page in meta["pages"]:
        with Image.open(doc_dir / page["png"]) as image:
            boxes = [
                f["bbox"]
                for f in findings
                if f.get("page") == page["index"] and f.get("bbox")
            ]
            redacted = apply_redactions(image.convert("RGB"), boxes, style)
            out_name = f"redacted_{page['index']}.png"
            redacted.save(doc_dir / out_name)
            redacted_paths.append(str(doc_dir / out_name))

    if meta["kind"] == "image":
        first = redacted_paths[0]
        data = Path(first).read_bytes()
        return {
            "bytes": data,
            "filename": _download_name(meta["filename"], "_censurado", ".png"),
            "media_type": "image/png",
        }

    pdf_path = doc_dir / "redacted.pdf"
    images_to_pdf(redacted_paths, str(pdf_path))
    return {
        "bytes": pdf_path.read_bytes(),
        "filename": _download_name(meta["filename"], "_censurado", ".pdf"),
        "media_type": "application/pdf",
    }


def cleanup_storage() -> None:
    now = time.time()
    for entry in config.STORAGE_DIR.iterdir():
        if not entry.is_dir():
            continue
        try:
            if now - entry.stat().st_mtime > config.STORAGE_TTL_SECONDS:
                for child in entry.iterdir():
                    child.unlink(missing_ok=True)
                entry.rmdir()
        except OSError:
            continue


class _TextOcr:
    def __init__(self, text: str) -> None:
        self.text = text
        self.words = []
