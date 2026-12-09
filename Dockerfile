FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        curl \
        ca-certificates \
        libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt ./
RUN pip install -r requirements.txt \
    && pip install https://github.com/explosion/spacy-models/releases/download/es_core_news_sm-3.8.0/es_core_news_sm-3.8.0-py3-none-any.whl

COPY backend ./backend
COPY frontend ./frontend
COPY deploy/entrypoint.sh /usr/local/bin/esccudo-entrypoint
RUN chmod +x /usr/local/bin/esccudo-entrypoint

ENV ESCCUDO_AI_DIR=/data/.ai \
    ESCCUDO_LOCAL_AI_PORT=8082 \
    ESCCUDO_LOCAL_AI_SERVER=/data/.ai/llama/llama-server \
    ESCCUDO_STORAGE=/data/storage \
    ESCCUDO_HOST=0.0.0.0 \
    PORT=8080

VOLUME ["/data"]
EXPOSE 8080

CMD ["esccudo-entrypoint"]
