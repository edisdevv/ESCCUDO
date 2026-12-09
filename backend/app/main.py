from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from . import ai, config, local_ai, pipeline, security

_LOCAL_PROVIDERS = {"auto", "local", "llama", "llama.cpp", "llamacpp"}


@asynccontextmanager
async def lifespan(_: FastAPI):
    pipeline.cleanup_storage()
    if config.AI_ENABLED and config.AI_PROVIDER in _LOCAL_PROVIDERS:
        try:
            await asyncio.to_thread(local_ai.start)
        except Exception:
            pass
    try:
        yield
    finally:
        local_ai.stop()


app = FastAPI(
    title="ESCCUDO",
    description="Detecta y censura datos sensibles localmente",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


@app.get("/api/health")
def health() -> dict:
    return {
        "ok": True,
        "tesseract": config.TESSERACT_CMD,
        "tessdata": config.TESSDATA_DIR,
        "ocr_lang": config.OCR_LANG,
        "max_mb": config.MAX_UPLOAD_MB,
        "ai_enabled": ai.available(),
        "ai_provider": ai.provider(),
        "ai_model": ai.model_name(),
        "ai_local": local_ai.status(),
    }


async def _read_upload(upload: UploadFile) -> bytes:
    data = await upload.read()
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"El archivo supera el limite de {config.MAX_UPLOAD_MB} MB.",
        )
    if not data:
        raise HTTPException(status_code=400, detail="El archivo esta vacio.")
    return data


@app.post("/api/scan")
async def scan(
    file: UploadFile | None = File(default=None),
    text: str | None = Form(default=None),
    options: str | None = Form(default=None),
) -> dict:
    pipeline.cleanup_storage()
    try:
        if file is not None and file.filename:
            data = await _read_upload(file)
            suffix = Path(file.filename).suffix.lower()
            if suffix == ".pdf" or file.content_type == "application/pdf":
                return pipeline.scan_pdf(data, file.filename, options=options)
            return pipeline.scan_image(data, file.filename, options=options)
        if text and text.strip():
            return pipeline.scan_text(text, options=options)
        raise HTTPException(status_code=400, detail="Envia un archivo o un texto para escanear.")
    except pipeline.ProcessingError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/doc/{doc_id}/page/{index}")
def page(doc_id: str, index: int) -> FileResponse:
    try:
        path = pipeline.page_path(doc_id, index)
    except pipeline.ProcessingError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not path.exists():
        raise HTTPException(status_code=404, detail="Pagina no encontrada")
    return FileResponse(path, media_type="image/png")


@app.post("/api/redact")
def redact(
    document_id: str = Form(...),
    finding_ids: str = Form(default=""),
    style: str = Form(default="black"),
) -> Response:
    ids = [item.strip() for item in finding_ids.split(",") if item.strip()]
    try:
        result = pipeline.redact(document_id, ids, style)
    except pipeline.ProcessingError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    filename = result["filename"]
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    return Response(
        content=result["bytes"],
        media_type=result["media_type"],
        headers=headers,
    )


@app.post("/api/phishing")
async def phishing_scan(
    file: UploadFile | None = File(default=None),
    text: str | None = Form(default=None),
) -> dict:
    try:
        if file is not None and file.filename:
            data = await _read_upload(file)
            suffix = Path(file.filename).suffix.lower()
            if suffix == ".pdf" or file.content_type == "application/pdf":
                # extract text from pdf for phishing + run file risk
                import pymupdf as fitz
                from .ocr import ocr_image, prepare_image
                from PIL import Image
                import io as _io
                extracted_parts: list[str] = []
                try:
                    doc = fitz.open(stream=data, filetype="pdf")
                    for page in doc:
                        t = page.get_text() or ""
                        if len(t.strip()) >= 20:
                            extracted_parts.append(t)
                        else:
                            # scanned page: OCR fallback
                            pix = page.get_pixmap(dpi=config.PDF_DPI)
                            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                            ocr = ocr_image(prepare_image(img))
                            if ocr.text.strip():
                                extracted_parts.append(ocr.text)
                    doc.close()
                except Exception:
                    pass
                extracted = "\n".join(extracted_parts)
                phish = security.analyze_phishing_text(extracted)
                phish["extracted_text"] = extracted
                fr = security.analyze_file_risk(file.filename, data)
                return {"kind": "pdf", "phishing": phish, "file_risk": fr}
            # image: OCR for phishing + no file-risk (not meaningful)
            if suffix in config.ACCEPTED_IMAGE_EXT or (file.content_type or "").startswith("image/"):
                phish = security.analyze_image_bytes_for_phishing(data)
                return {"kind": "image", "phishing": phish, "file_risk": None}
            # other document types: static file risk analysis only
            fr = security.analyze_file_risk(file.filename, data)
            phish = {"verdict":"Sin analisis de phishing","verdict_level":"safe","score":0,"indicators":[{"title":"Sin texto analizable","detail":"Para este tipo de archivo se realizo solo analisis estatico de riesgo (no OCR de correo).","severity":"info"}],"urls":[],"tips":fr.get("tips",[]),"text_excerpt":""}
            return {"kind": "file", "phishing": phish, "file_risk": fr}
        if text and text.strip():
            return {"kind": "text", "phishing": security.analyze_phishing_text(text), "file_risk": None}
        raise HTTPException(status_code=400, detail="Envia una captura, PDF o texto del correo.")
    except pipeline.ProcessingError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


if config.FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(config.FRONTEND_DIR), html=True), name="static")
