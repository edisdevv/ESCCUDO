from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from . import config, pipeline


@asynccontextmanager
async def lifespan(_: FastAPI):
    pipeline.cleanup_storage()
    yield


app = FastAPI(
    title="ESCCUDO",
    description="Detecta y censura datos sensibles localmente",
    lifespan=lifespan,
)


@app.get("/api/health")
def health() -> dict:
    return {
        "ok": True,
        "tesseract": config.TESSERACT_CMD,
        "tessdata": config.TESSDATA_DIR,
        "ocr_lang": config.OCR_LANG,
        "max_mb": config.MAX_UPLOAD_MB,
    }


async def _read_upload(upload: UploadFile) -> bytes:
    data = await upload.read()
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"El archivo supera el límite de {config.MAX_UPLOAD_MB} MB.",
        )
    if not data:
        raise HTTPException(status_code=400, detail="El archivo está vacío.")
    return data


@app.post("/api/scan")
async def scan(
    file: UploadFile | None = File(default=None),
    text: str | None = Form(default=None),
) -> dict:
    pipeline.cleanup_storage()
    try:
        if file is not None and file.filename:
            data = await _read_upload(file)
            suffix = Path(file.filename).suffix.lower()
            if suffix == ".pdf" or file.content_type == "application/pdf":
                return pipeline.scan_pdf(data, file.filename)
            return pipeline.scan_image(data, file.filename)
        if text and text.strip():
            return pipeline.scan_text(text)
        raise HTTPException(status_code=400, detail="Envía un archivo o un texto para escanear.")
    except pipeline.ProcessingError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/doc/{doc_id}/page/{index}")
def page(doc_id: str, index: int) -> FileResponse:
    try:
        path = pipeline.page_path(doc_id, index)
    except pipeline.ProcessingError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if not path.exists():
        raise HTTPException(status_code=404, detail="Página no encontrada")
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


if config.FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(config.FRONTEND_DIR), html=True), name="static")
