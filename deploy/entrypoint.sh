#!/usr/bin/env sh
set -eu

AI_DIR="${ESCCUDO_AI_DIR:-/data/.ai}"
MODELS_DIR="$AI_DIR/models"
LLAMA_DIR="$AI_DIR/llama"
MODEL_NAME="${ESCCUDO_LOCAL_AI_MODEL:-qwen2.5-3b-instruct-q4_k_m}"
MODEL_FILE="$MODELS_DIR/$MODEL_NAME.gguf"
MODEL_URL="${ESCCUDO_LOCAL_AI_MODEL_URL:-https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf}"
MODEL_SHA256="${ESCCUDO_LOCAL_AI_MODEL_SHA256:-626b4a6678b86442240e33df819e00132d3ba7dddfe1cdc4fbb18e0a9615c62d}"
LLAMA_TAG="${ESCCUDO_LLAMA_TAG:-b12977}"
LLAMA_ARCHIVE="llama-$LLAMA_TAG-bin-ubuntu-x64.tar.gz"
LLAMA_URL="https://github.com/ggml-org/llama.cpp/releases/download/$LLAMA_TAG/$LLAMA_ARCHIVE"

log() { echo "[esccudo] $*"; }

log "preparando datos en $AI_DIR"
mkdir -p "$MODELS_DIR" "$LLAMA_DIR" "${ESCCUDO_STORAGE:-/data/storage}"

model_size="$(stat -c%s "$MODEL_FILE" 2>/dev/null || echo 0)"
if [ "$model_size" -lt 1000000000 ]; then
  log "descargando modelo $MODEL_NAME (2.0 GB, solo la primera vez)..."
  rm -f "$MODEL_FILE.part"
  curl --fail --location --retry 5 --retry-delay 5 \
    --output "$MODEL_FILE.part" "$MODEL_URL"
  log "verificando SHA256 del modelo..."
  echo "$MODEL_SHA256  $MODEL_FILE.part" | sha256sum -c -
  mv "$MODEL_FILE.part" "$MODEL_FILE"
fi

if ! find "$LLAMA_DIR" -type f -name llama-server -perm -u+x | grep -q .; then
  log "descargando llama.cpp $LLAMA_TAG..."
  archive="/tmp/$LLAMA_ARCHIVE"
  curl --fail --location --retry 5 --retry-delay 5 --output "$archive" "$LLAMA_URL"
  tar -xzf "$archive" -C "$LLAMA_DIR" --strip-components=1
  rm -f "$archive"
  find "$LLAMA_DIR" -type f -name 'llama-server*' -exec chmod +x {} \;
fi

SERVER_PATH="$(find "$LLAMA_DIR" -type f -name llama-server -perm -u+x | head -n 1)"
if [ -z "$SERVER_PATH" ]; then
  log "ERROR: no se encontro el binario llama-server"
  exit 1
fi

log "iniciando backend (modelo: $MODEL_NAME)"
export ESCCUDO_AI_DIR="$AI_DIR"
export ESCCUDO_LOCAL_AI_MODEL_FILE="$MODEL_FILE"
export ESCCUDO_LOCAL_AI_SERVER="$SERVER_PATH"
export ESCCUDO_STORAGE="${ESCCUDO_STORAGE:-/data/storage}"
export LD_LIBRARY_PATH="$(dirname "$SERVER_PATH"):${LD_LIBRARY_PATH:-}"

exec uvicorn app.main:app --app-dir /app/backend --host 0.0.0.0 --port "${PORT:-8080}"
