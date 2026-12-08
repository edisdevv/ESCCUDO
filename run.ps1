# ESCCUDO - arranca la app en http://127.0.0.1:8000
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$venv = Join-Path $root ".venv"
$py = Join-Path $venv "Scripts\python.exe"

if (-not (Test-Path $py)) {
    Write-Host "Creando entorno virtual e instalando dependencias..." -ForegroundColor Yellow
    python -m venv $venv
    & $py -m pip install --upgrade pip | Out-Null
    & $py -m pip install -r (Join-Path $root "requirements.txt")
}

$env:TESSDATA_PREFIX = Join-Path $root "backend\tessdata"

& $py -c "import spacy, sys; sys.exit(0 if spacy.util.is_package('es_core_news_sm') else 1)" | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "Descargando modelo NER en espanol (una sola vez)..." -ForegroundColor Yellow
    & $py -m spacy download es_core_news_sm
}

$tess = Join-Path $env:ProgramFiles "Tesseract-OCR\tesseract.exe"
if (-not (Test-Path $tess)) {
    Write-Host "Aviso: no se encontro Tesseract en '$tess'." -ForegroundColor Yellow
    Write-Host "Instalalo con:  winget install UB-Mannheim.TesseractOCR" -ForegroundColor Yellow
}

Write-Host "ESCCUDO disponible en http://127.0.0.1:8000" -ForegroundColor Green
& $py -m uvicorn app.main:app --app-dir (Join-Path $root "backend") --host 127.0.0.1 --port 8000
