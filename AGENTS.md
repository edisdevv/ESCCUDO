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
- Smoke check: `GET http://127.0.0.1:8000/api/health` (reports `ai_enabled`, `ai_provider`, `ai_model`, `ai_local`).
- AI local (incluida): `.\run.ps1` descarga ~2 GB la primera vez en `backend/.ai/` (runtime llama.cpp nightly `*-bin-win-cpu-x64.zip` + `qwen2.5-3b-instruct-q4_k_m.gguf`, verifica SHA256), arranca `llama-server` en `127.0.0.1:8082` y lo usa para todos los usuarios. `.\run.ps1 -SetupOnly` solo descarga. Sin los archivos o con `ESCCUDO_AI=0` cae a deteccion local.
- IA nube opcional (DeepAI): `$env:DEEPAI_API_KEY` y `ESCCUDO_AI_PROVIDER=deepai`; `auto` (default) prefiere local y usa DeepAI solo si no hay IA local. Tuning local: `ESCCUDO_LOCAL_AI_PORT`, `ESCCUDO_LOCAL_AI_MODEL`, `ESCCUDO_LOCAL_AI_THREADS`, `ESCCUDO_LOCAL_AI_MAX_CHARS`, `ESCCUDO_AI_TYPES` (default `name,address,secret`; `all` para todos).
- Quick end-to-end check (no server): `cd backend; ..\.venv\Scripts\python.exe selftest.py` (writes artifacts to `backend/_selftest_out/`; forces `ESCCUDO_AI=0`).
- No lint/typecheck/CI config in repo. For Python changes run at least `.\.venv\Scripts\python.exe -m py_compile backend/app/<changed>.py` (and/or `selftest.py`).

## Deploy (Vercel frontend + Fly.io backend)
- Frontend estatico en Vercel: `vercel.json` sirve `frontend/` (`outputDirectory`). En `frontend/config.js` definir `window.ESCCUDO_API_BASE = "https://<app>.fly.dev"` (vacio = mismo origen, uso local).
- Backend con IA local en Fly.io: `Dockerfile` + `deploy/entrypoint.sh` + `fly.toml`. Cambia `app` en `fly.toml` si el nombre esta tomado. Primera vez: `fly volumes create esccudo_data --region scl --size 10`, luego `fly deploy`. El entrypoint descarga modelo (~2 GB) y llama.cpp Linux en el volumen `/data/.ai` si faltan; uvicorn escucha en `0.0.0.0:8080`.
- CORS configurable con `ESCCUDO_CORS_ORIGINS` (default `*`; acepta lista separada por comas). `main.py` expone `Content-Disposition` para descargas cross-origin.
- Fly mantiene 1 maquina encendida (`auto_stop_machines = "off"`, `min_machines_running = 1`) y 4 GB RAM para que la IA local este siempre disponible; sin volumen o con `ESCCUDO_AI=0` cae a deteccion local.
- Vercel no puede hospedar este backend (modelo 2 GB, proceso `llama-server`, OCR, filesystem persistente); solo el frontend.

## Architecture notes (non-obvious)
- `backend/app/config.py`: resolves Tesseract (`ESCCUDO_TESSERACT` / common Windows paths / PATH), tessdata (`backend/tessdata`, also sets `TESSDATA_PREFIX`), storage (`backend/.storage`, TTL cleanup), `ESCCUDO_MAX_MB` (default 25), PDF DPI.
- `pipeline.scan_pdf`: text-mode when every page has >=3 extracted words; uses PyMuPDF word boxes mapped to rendered page coords and keeps `rect_pt` for real PDF redaction. Otherwise raster/OCR mode. Both modes iterate all pages and run image moderation per rendered page.
- `pipeline.redact`: text PDFs use real PyMuPDF redaction when selected findings have `rect_pt`; if selected findings include image-only moderation boxes (bbox-only, no `rect_pt`), it falls back to raster redaction/rebuild.
- `/api/scan` accepts `options` as a JSON string form field (category toggles). `/api/phishing` is separate heuristic risk analysis (not malware confirmation); for PDFs it extracts embedded text and OCRs scanned/low-text pages.
- `backend/app/layout.py`: geometric name detector for tables/columns; reconstructs full names split across two text lines (by x-band) so they get a correct bbox. Runs when `name` is enabled.
- `backend/app/ai.py`: provider-agnostic AI pass over the full page text (stdlib `urllib`, no extra deps). Returns `(type, value)` pairs; values are mapped back to word boxes via a tolerant token matcher. Default provider is local (`local_ai.py` + llama.cpp, OpenAI-compatible `/v1/chat/completions`); DeepAI is optional. Failures fall back to local detection.
- `backend/app/local_ai.py`: detects/starts/stops the bundled `llama-server` (`.exe` on Windows; Linux binary on Fly). Started from FastAPI lifespan and by `run.ps1`; health probe is cached. Downloads are owned by `run.ps1` (Windows) or `deploy/entrypoint.sh` (Fly), not by the app.
- Optional deps degrade gracefully: spaCy `es_core_news_sm` (name/address NER) and `nudenet` (NSFW image moderation). Missing model/package reduces detection but app still runs.

## Frontend/conventions
- Plain JS/CSS/HTML (no bundler). After changing `frontend/app.js` or `frontend/styles.css`, bump cache-bust query versions in `frontend/index.html` (`styles.css?v=`, `app.js?v=`; also `config.js?v=` when edited) or browsers may keep stale JS.
- Validate JS syntax after edits: `node --check frontend/app.js`.
- UI text is Spanish; keep wording/encoding clean (avoid mojibake). Existing README has some legacy encoding artifacts.

## Gotchas
- `run.ps1`/manual uvicorn must use `--app-dir backend` so `app.main:app` imports resolve.
- Por defecto la app escucha en `127.0.0.1` (uso local). Para que otros equipos entren a la pagina: `$env:ESCCUDO_HOST = "0.0.0.0"` antes de `run.ps1`; la app no tiene autenticacion, usalo solo en una red de confianza.
- Scanned PDFs/images depend on local Tesseract + `backend/tessdata` (`spa+eng`).
- Scan state is ephemeral (`backend/.storage`, TTL); "documento ya no esta disponible" means rescan.
- UI preview shows page 1, but scan/redaction logic iterates all PDF pages. For "archivo no lee completo" reports, confirm file type/size (`ESCCUDO_MAX_MB`) and which mode (scan vs phishing); phishing PDF analysis now includes OCR fallback for scanned/low-text pages.
