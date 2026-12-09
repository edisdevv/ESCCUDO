# ESCCUDO - arranca la app en http://127.0.0.1:8000
# La IA local (llama.cpp + Qwen2.5-3B) se descarga y se inicia automaticamente
# la primera vez, de modo que todos los usuarios de la pagina la tienen incluida.
param(
    [switch]$SetupOnly
)

$ErrorActionPreference = "Stop"
try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12 } catch { }

$root = $PSScriptRoot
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

# ------------------------------- IA local ----------------------------------
$aiDir = Join-Path $root "backend\.ai"
$llamaDir = Join-Path $aiDir "llama"
$modelsDir = Join-Path $aiDir "models"
$modelFile = Join-Path $modelsDir "qwen2.5-3b-instruct-q4_k_m.gguf"
$modelUrl = "https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf?download=true"
$modelSha = "626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d"
$modelSize = [long]2104932768
$aiPort = if ($env:ESCCUDO_LOCAL_AI_PORT) { [int]$env:ESCCUDO_LOCAL_AI_PORT } else { 8082 }
$bindHost = if ($env:ESCCUDO_HOST) { $env:ESCCUDO_HOST } else { "127.0.0.1" }
$bindPort = if ($env:ESCCUDO_PORT) { [int]$env:ESCCUDO_PORT } else { 8000 }

function Get-RemoteFile {
    param(
        [string]$Url,
        [string]$Dest,
        [long]$ExpectedSize = 0,
        [string]$Sha256 = ""
    )
    if (Test-Path -LiteralPath $Dest) {
        if ($ExpectedSize -gt 0 -and (Get-Item -LiteralPath $Dest).Length -eq $ExpectedSize) { return }
        Remove-Item -LiteralPath $Dest -Force
    }
    $part = "$Dest.part"
    if (Test-Path -LiteralPath $part) { Remove-Item -LiteralPath $part -Force }
    $dir = Split-Path -Parent $Dest
    if ($dir) { New-Item -ItemType Directory -Force -Path $dir | Out-Null }
    Write-Host "  descargando $(Split-Path -Leaf $Dest)..." -ForegroundColor DarkCyan
    $client = New-Object System.Net.WebClient
    try { $client.DownloadFile($Url, $part) } finally { $client.Dispose() }
    if ($ExpectedSize -gt 0) {
        $size = (Get-Item -LiteralPath $part).Length
        if ($size -ne $ExpectedSize) {
            Remove-Item -LiteralPath $part -Force
            throw "Tamano inesperado ($size != $ExpectedSize)"
        }
    }
    if ($Sha256) {
        $hash = (Get-FileHash -LiteralPath $part -Algorithm SHA256).Hash.ToLower()
        if ($hash -ne $Sha256) {
            Remove-Item -LiteralPath $part -Force
            throw "Checksum SHA256 invalido"
        }
    }
    Move-Item -LiteralPath $part -Destination $Dest -Force
}

function Resolve-LlamaTag {
    if ($env:ESCCUDO_LLAMA_TAG) { return $env:ESCCUDO_LLAMA_TAG.Trim() }
    try {
        $page = Invoke-WebRequest -Uri "https://github.com/ggml-org/llama.cpp/releases/latest" -UseBasicParsing -TimeoutSec 60
        $m = [regex]::Match($page.Content, 'Nightly build:\s*(?:<[^>]+>\s*)?(b\d+)')
        if ($m.Success) { return $m.Groups[1].Value }
        $tags = [regex]::Matches($page.Content, 'releases/tag/(b\d+)') |
            ForEach-Object { $_.Groups[1].Value } |
            Select-Object -Unique
        if ($tags) {
            return ($tags | Sort-Object { [int]($_ -replace '^b', '') } | Select-Object -Last 1)
        }
    } catch { }
    return "b12977"
}

function Ensure-LlamaServer {
    $existing = Get-ChildItem -LiteralPath $llamaDir -Recurse -Filter "llama-server.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($existing) { return $existing.FullName }
    New-Item -ItemType Directory -Force -Path $llamaDir | Out-Null
    $tag = Resolve-LlamaTag
    $zipName = "llama-$tag-bin-win-cpu-x64.zip"
    $zipUrl = "https://github.com/ggml-org/llama.cpp/releases/download/$tag/$zipName"
    $tmpZip = Join-Path $env:TEMP $zipName
    Get-RemoteFile -Url $zipUrl -Dest $tmpZip
    $extract = Join-Path $env:TEMP ("esccudo-llama-" + [guid]::NewGuid().ToString("N"))
    New-Item -ItemType Directory -Force -Path $extract | Out-Null
    Expand-Archive -LiteralPath $tmpZip -DestinationPath $extract -Force
    $found = Get-ChildItem -LiteralPath $extract -Recurse -Filter "llama-server.exe" | Select-Object -First 1
    if (-not $found) { throw "El paquete de llama.cpp no contiene llama-server.exe" }
    Copy-Item -Path (Join-Path $found.Directory.FullName "*") -Destination $llamaDir -Recurse -Force
    Remove-Item -LiteralPath $extract -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $tmpZip -Force -ErrorAction SilentlyContinue
    return (Join-Path $llamaDir "llama-server.exe")
}

function Start-LlamaServer {
    param([string]$Exe)
    New-Item -ItemType Directory -Force -Path $aiDir | Out-Null
    $logOut = Join-Path $aiDir "llama-server.log"
    $logErr = Join-Path $aiDir "llama-server.err.log"
    $threads = [Environment]::ProcessorCount
    $argString = '-m "' + $modelFile + '" --host 127.0.0.1 --port ' + $aiPort + ' -c 8192 -t ' + $threads + ' --parallel 1'
    Write-Host "Iniciando IA local (Qwen2.5-3B, $threads hilos)..." -ForegroundColor Cyan
    return Start-Process -FilePath $Exe -ArgumentList $argString -WorkingDirectory (Split-Path -Parent $Exe) -RedirectStandardOutput $logOut -RedirectStandardError $logErr -PassThru -WindowStyle Hidden
}

function Wait-LlamaServer {
    param([int]$TimeoutSec = 180, $Process = $null)
    $url = "http://127.0.0.1:$aiPort/health"
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        if ($Process -and $Process.HasExited) { return $false }
        try {
            $response = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 2
            if ($response.StatusCode -eq 200) { return $true }
        } catch { }
        Start-Sleep -Milliseconds 800
    }
    return $false
}

$llamaProc = $null
$aiDisabled = $env:ESCCUDO_AI -in @("0", "false", "no", "off")
if ($aiDisabled) {
    Write-Host "IA desactivada (ESCCUDO_AI=0); solo deteccion local." -ForegroundColor Yellow
} else {
    Write-Host "Preparando IA local incluida..." -ForegroundColor Cyan
    try {
        Get-RemoteFile -Url $modelUrl -Dest $modelFile -ExpectedSize $modelSize -Sha256 $modelSha
        $serverExe = Ensure-LlamaServer
        if ($SetupOnly) {
            Write-Host "IA local lista: $modelFile" -ForegroundColor Green
        } else {
            $already = $false
            try {
                $response = Invoke-WebRequest -Uri "http://127.0.0.1:$aiPort/health" -UseBasicParsing -TimeoutSec 2
                if ($response.StatusCode -eq 200) { $already = $true }
            } catch { }
            if ($already) {
                Write-Host "IA local ya estaba activa." -ForegroundColor Green
            } else {
                $llamaProc = Start-LlamaServer -Exe $serverExe
                if (Wait-LlamaServer -TimeoutSec 180 -Process $llamaProc) {
                    Write-Host "IA local lista." -ForegroundColor Green
                } else {
                    Write-Host "Aviso: la IA local no respondio. Revisa backend\.ai\llama-server.err.log" -ForegroundColor Yellow
                    if ($llamaProc -and -not $llamaProc.HasExited) {
                        Stop-Process -Id $llamaProc.Id -Force -ErrorAction SilentlyContinue
                    }
                    $llamaProc = $null
                }
            }
        }
    } catch {
        Write-Host "Aviso: no se pudo preparar la IA local: $($_.Exception.Message)" -ForegroundColor Yellow
        Write-Host "La app seguira con deteccion local. Puedes reintentar con: .\run.ps1 -SetupOnly" -ForegroundColor Yellow
    }
}

if ($SetupOnly) {
    if (-not $aiDisabled) { Write-Host "Configuracion de IA completada." -ForegroundColor Green }
    exit 0
}

$url = "http://$bindHost`:$bindPort"
Write-Host "ESCCUDO disponible en $url" -ForegroundColor Green
try {
    & $py -m uvicorn app.main:app --app-dir (Join-Path $root "backend") --host $bindHost --port $bindPort
} finally {
    if ($llamaProc -and -not $llamaProc.HasExited) {
        Stop-Process -Id $llamaProc.Id -Force -ErrorAction SilentlyContinue
    }
}
