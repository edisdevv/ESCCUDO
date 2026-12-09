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

# Origenes permitidos por CORS cuando el frontend se sirve desde otro dominio
# (por ejemplo Vercel). "*" permite cualquier origen; se puede restringir con
# una lista separada por comas en ESCCUDO_CORS_ORIGINS.
CORS_ORIGINS = [
    origin.strip()
    for origin in os.environ.get("ESCCUDO_CORS_ORIGINS", "*").split(",")
    if origin.strip()
] or ["*"]

# --- Escaneo con IA ---
# La IA local (llama.cpp + GGUF) es la opcion por defecto: se descarga e inicia
# sola con run.ps1, de modo que todos los usuarios de la pagina la tienen sin
# configurar nada. DeepAI queda como respaldo opcional (solo si hay key).
AI_ENABLED = os.environ.get("ESCCUDO_AI", "1").strip().lower() not in {"0", "false", "no", "off"}
# auto: local si esta disponible, luego DeepAI si hay key. Otros: local|deepai|off
AI_PROVIDER = os.environ.get("ESCCUDO_AI_PROVIDER", "auto").strip().lower()
# Tipos que se delegan a la IA. "all" = todos los tipos habilitados en la UI.
AI_TYPES = {
    token.strip().lower()
    for token in os.environ.get("ESCCUDO_AI_TYPES", "name,address,secret").split(",")
    if token.strip()
}

AI_DIR = Path(os.environ.get("ESCCUDO_AI_DIR", str(BASE_DIR / ".ai")))
LOCAL_AI_PORT = int(os.environ.get("ESCCUDO_LOCAL_AI_PORT", "8082"))
LOCAL_AI_URL = os.environ.get(
    "ESCCUDO_LOCAL_AI_URL", f"http://127.0.0.1:{LOCAL_AI_PORT}"
).rstrip("/")
LOCAL_AI_MODEL = os.environ.get("ESCCUDO_LOCAL_AI_MODEL", "qwen2.5-3b-instruct-q4_k_m")
LOCAL_AI_MODEL_FILE = Path(
    os.environ.get(
        "ESCCUDO_LOCAL_AI_MODEL_FILE", str(AI_DIR / "models" / f"{LOCAL_AI_MODEL}.gguf")
    )
)
LOCAL_AI_SERVER = Path(
    os.environ.get("ESCCUDO_LOCAL_AI_SERVER", str(AI_DIR / "llama" / "llama-server.exe"))
)
LOCAL_AI_TIMEOUT = int(os.environ.get("ESCCUDO_LOCAL_AI_TIMEOUT", "240"))
LOCAL_AI_START_TIMEOUT = int(os.environ.get("ESCCUDO_LOCAL_AI_START_TIMEOUT", "180"))
LOCAL_AI_CTX = int(os.environ.get("ESCCUDO_LOCAL_AI_CTX", "8192"))
LOCAL_AI_THREADS = int(
    os.environ.get("ESCCUDO_LOCAL_AI_THREADS", str(max(2, os.cpu_count() or 4)))
)
LOCAL_AI_MAX_CHARS = int(os.environ.get("ESCCUDO_LOCAL_AI_MAX_CHARS", "6000"))

DEEPAI_API_KEY = (os.environ.get("DEEPAI_API_KEY") or os.environ.get("ESCCUDO_DEEPAI_KEY") or "").strip()
DEEPAI_URL = os.environ.get("ESCCUDO_DEEPAI_URL", "https://api.deepai.org/hacking_is_a_serious_crime")
DEEPAI_MODEL = os.environ.get("ESCCUDO_DEEPAI_MODEL", "standard")
DEEPAI_TIMEOUT = int(os.environ.get("ESCCUDO_DEEPAI_TIMEOUT", "60"))
DEEPAI_MAX_CHARS = int(os.environ.get("ESCCUDO_DEEPAI_MAX_CHARS", "6000"))

ACCEPTED_IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
