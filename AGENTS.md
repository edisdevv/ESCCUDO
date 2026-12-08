# AGENTS.md (ESCCUDO)

## What this is
- Local FastAPI app (`backend/app`) + static frontend (`frontend/`, no build). UI is served at `/` and API under `/api/*` (`backend/app/main.py` mounts `frontend` last).
- Core flow: upload image/PDF or paste text -> OCR/extract -> detect sensitive data + moderation -> store scan in `backend/.storage/<doc_id>/` (`meta.json`, rendered page PNGs) -> redact selected findings and download.

## Run / verify
- Start (preferred): `.\run.ps1` (creates `.venv`, installs `requirements.txt`, downloads spaCy `es_core_news_sm` if missing, sets `TESSDATA_PREFIX`, runs uvicorn on `127.0.0.1:8000`).
- Manual run:
  ```powershell
  python -m venv .venv
  .\.venv\Scripts\python.exe -m pip install -r requirements.txt
  $env:TESSDATA_PREFIX = "$PWD\backend\tessdata"
  .\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
  ```
- Smoke check: `GET http://127.0.0.1:8000/api/health`.
- Quick end-to-end check (no server): `cd backend; ..\.venv\Scripts\python.exe selftest.py` (writes artifacts to `backend/_selftest_out/`).
- No lint/typecheck/CI config in repo. For Python changes run at least `.\.venv\Scripts\python.exe -m py_compile backend/app/<changed>.py` (and/or `selftest.py`).

## Architecture notes (non-obvious)
- `backend/app/config.py`: resolves Tesseract (`ESCCUDO_TESSERACT` / common Windows paths / PATH), tessdata (`backend/tessdata`, also sets `TESSDATA_PREFIX`), storage (`backend/.storage`, TTL cleanup), `ESCCUDO_MAX_MB` (default 25), PDF DPI.
- `pipeline.scan_pdf`: text-mode when every page has >=3 extracted words; uses PyMuPDF word boxes mapped to rendered page coords and keeps `rect_pt` for real PDF redaction. Otherwise raster/OCR mode. Both modes iterate all pages and run image moderation per rendered page.
- `pipeline.redact`: text PDFs use real PyMuPDF redaction when selected findings have `rect_pt`; if selected findings include image-only moderation boxes (bbox-only, no `rect_pt`), it falls back to raster redaction/rebuild.
- `/api/scan` accepts `options` as a JSON string form field (category toggles). `/api/phishing` is separate heuristic risk analysis (not malware confirmation); for PDFs it extracts embedded text and OCRs scanned/low-text pages.
- Optional deps degrade gracefully: spaCy `es_core_news_sm` (name/address NER) and `nudenet` (NSFW image moderation). Missing model/package reduces detection but app still runs.

## Frontend/conventions
- Plain JS/CSS/HTML (no bundler). After changing `frontend/app.js` or `frontend/styles.css`, bump cache-bust query versions in `frontend/index.html` (`styles.css?v=`, `app.js?v=`) or browsers may keep stale JS.
- Validate JS syntax after edits: `node --check frontend/app.js`.
- UI text is Spanish; keep wording/encoding clean (avoid mojibake). Existing README has some legacy encoding artifacts.

## Gotchas
- `run.ps1`/manual uvicorn must use `--app-dir backend` so `app.main:app` imports resolve.
- Scanned PDFs/images depend on local Tesseract + `backend/tessdata` (`spa+eng`).
- Scan state is ephemeral (`backend/.storage`, TTL); "documento ya no esta disponible" means rescan.
- UI preview shows page 1, but scan/redaction logic iterates all PDF pages. For "archivo no lee completo" reports, confirm file type/size (`ESCCUDO_MAX_MB`) and which mode (scan vs phishing); phishing PDF analysis now includes OCR fallback for scanned/low-text pages.
