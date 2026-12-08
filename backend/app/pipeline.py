from __future__ import annotations

import io
import json
import time
import uuid
from pathlib import Path
from typing import Optional

import pymupdf as fitz
from PIL import Image

from . import config
from .detectors import detect, finding_meta
from .ocr import assemble, bbox_for_span, ocr_image, prepare_image
from .redact import apply_redactions, images_to_pdf, redact_text


class ProcessingError(Exception):
    pass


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
    }


def _build_findings(ocr_result, page_index: int) -> list[dict]:
    findings = []
    for counter, match in enumerate(detect(ocr_result.text)):
        meta = finding_meta(match.type)
        findings.append(
            {
                "id": f"f{counter}",
                "type": match.type,
                "label": meta["label"],
                "severity": meta["severity"],
                "reason": meta["reason"],
                "value": match.value,
                "page": page_index,
                "bbox": bbox_for_span(ocr_result, match.start, match.end),
                "start": match.start,
                "end": match.end,
            }
        )
    return findings


def scan_text(text: str) -> dict:
    doc_id, doc_dir = _new_doc_dir()
    findings = _build_findings(ocr_result=_TextOcr(text), page_index=0)
    for finding in findings:
        finding["bbox"] = None
    meta = {
        "document_id": doc_id,
        "kind": "text",
        "filename": "texto.txt",
        "text": text,
        "pages": [],
        "findings": findings,
    }
    _write_meta(doc_dir, meta)
    return _public_view(meta)


def scan_image(data: bytes, filename: str) -> dict:
    try:
        image = prepare_image(Image.open(io.BytesIO(data)))
    except Exception as exc:  # noqa: BLE001
        raise ProcessingError("No se pudo abrir la imagen.") from exc

    doc_id, doc_dir = _new_doc_dir()
    png_name = "page_0.png"
    image.save(doc_dir / png_name)
    ocr_result = ocr_image(image)
    findings = _build_findings(ocr_result, page_index=0)
    meta = {
        "document_id": doc_id,
        "kind": "image",
        "filename": filename or "imagen.png",
        "pages": [
            {"index": 0, "width": image.width, "height": image.height, "png": png_name}
        ],
        "findings": findings,
    }
    _write_meta(doc_dir, meta)
    return _public_view(meta)


def scan_pdf(data: bytes, filename: str) -> dict:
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
    for index in range(page_count):
        page = document.load_page(index)
        pixmap = page.get_pixmap(dpi=config.PDF_DPI)
        image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
        png_name = f"page_{index}.png"
        image.save(doc_dir / png_name)

        if text_mode:
            rect = page.rect
            sx = image.width / rect.width if rect.width else 1.0
            sy = image.height / rect.height if rect.height else 1.0
            tokens = [
                {"text": w[4], "x": w[0], "y": w[1], "w": w[2] - w[0], "h": w[3] - w[1]}
                for w in page_words[index]
            ]
            layout = assemble(tokens)
            page_findings = _build_findings(layout, page_index=index)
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
            page_findings = _build_findings(layout, page_index=index)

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

    if meta["kind"] == "pdf" and meta.get("pdf_mode") == "text":
        return _redact_pdf_text(meta, findings, doc_dir)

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
