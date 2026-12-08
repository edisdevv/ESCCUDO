from __future__ import annotations

import os
import shutil
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BASE_DIR.parent
FRONTEND_DIR = PROJECT_DIR / "frontend"

TESSDATA_DIR = os.environ.get("ESCCUDO_TESSDATA", str(BASE_DIR / "tessdata"))
OCR_LANG = os.environ.get("ESCCUDO_OCR_LANG", "spa+eng")

os.environ.setdefault("TESSDATA_PREFIX", TESSDATA_DIR)


def _resolve_tesseract() -> str:
    env = os.environ.get("ESCCUDO_TESSERACT")
    if env and Path(env).exists():
        return env
    for candidate in (
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ):
        if Path(candidate).exists():
            return candidate
    found = shutil.which("tesseract")
    return found or "tesseract"


TESSERACT_CMD = _resolve_tesseract()

STORAGE_DIR = Path(os.environ.get("ESCCUDO_STORAGE", str(BASE_DIR / ".storage")))
STORAGE_DIR.mkdir(parents=True, exist_ok=True)

MAX_UPLOAD_MB = int(os.environ.get("ESCCUDO_MAX_MB", "25"))
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024
PDF_DPI = int(os.environ.get("ESCCUDO_PDF_DPI", "200"))
STORAGE_TTL_SECONDS = int(os.environ.get("ESCCUDO_TTL_SECONDS", str(2 * 60 * 60)))

ACCEPTED_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
