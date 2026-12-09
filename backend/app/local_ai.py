"""Gestor del servidor de IA local (llama.cpp + modelo GGUF).

El runtime y el modelo los descarga `run.ps1` la primera vez en `backend/.ai/`.
Este modulo solo los detecta y arranca `llama-server.exe`, que expone una API
compatible con OpenAI en `LOCAL_AI_URL`. Si los archivos no existen, la app
sigue funcionando con deteccion local (y DeepAI si hay key).
"""
from __future__ import annotations

import os
import subprocess
import threading
import time
import urllib.error
import urllib.request

from . import config

_lock = threading.Lock()
_process: subprocess.Popen | None = None
_owned = False
_stdout = None
_stderr = None

_probe_at = 0.0
_probe_ok = False


def _health(timeout: float = 1.0) -> bool:
    try:
        with urllib.request.urlopen(config.LOCAL_AI_URL + "/health", timeout=timeout) as response:
            return 200 <= response.status < 300
    except (urllib.error.URLError, OSError, ValueError):
        return False
    except Exception:
        return False


def probe(timeout: float = 1.0, ttl: float = 10.0) -> bool:
    """Indica si el servidor local responde. Cachea el resultado unos segundos."""
    global _probe_at, _probe_ok
    now = time.time()
    if now - _probe_at < ttl:
        return _probe_ok
    _probe_ok = _health(timeout)
    _probe_at = now
    return _probe_ok


def installed() -> bool:
    try:
        server = config.LOCAL_AI_SERVER
        model = config.LOCAL_AI_MODEL_FILE
        return server.is_file() and model.is_file() and model.stat().st_size > 100 * 1024 * 1024
    except OSError:
        return False


def _reset_probe(value: bool) -> None:
    global _probe_at, _probe_ok
    _probe_ok = value
    _probe_at = time.time()


def _open_logs():
    global _stdout, _stderr
    try:
        config.AI_DIR.mkdir(parents=True, exist_ok=True)
    except OSError:
        return
    try:
        _stdout = open(config.AI_DIR / "llama-server.log", "ab")
        _stderr = open(config.AI_DIR / "llama-server.err.log", "ab")
    except OSError:
        _stdout = None
        _stderr = None


def _close_logs() -> None:
    global _stdout, _stderr
    for handle in (_stdout, _stderr):
        try:
            if handle is not None:
                handle.close()
        except OSError:
            pass
    _stdout = None
    _stderr = None


def start(timeout: int | None = None) -> bool:
    """Arranca el servidor local si hace falta. Devuelve True si responde."""
    global _process, _owned
    if not installed():
        return False
    if probe(ttl=2.0):
        return True

    with _lock:
        if _health(timeout=2.0):
            _reset_probe(True)
            return True
        _open_logs()
        args = [
            str(config.LOCAL_AI_SERVER),
            "-m",
            str(config.LOCAL_AI_MODEL_FILE),
            "--host",
            "127.0.0.1",
            "--port",
            str(config.LOCAL_AI_PORT),
            "-c",
            str(config.LOCAL_AI_CTX),
            "-t",
            str(config.LOCAL_AI_THREADS),
            "--parallel",
            "1",
        ]
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            _process = subprocess.Popen(
                args,
                cwd=str(config.LOCAL_AI_SERVER.parent),
                stdin=subprocess.DEVNULL,
                stdout=_stdout,
                stderr=_stderr,
                creationflags=creationflags,
            )
        except OSError:
            _close_logs()
            _process = None
            return False
        _owned = True
        limit = timeout or config.LOCAL_AI_START_TIMEOUT
        deadline = time.time() + max(5, limit)
        while time.time() < deadline:
            if _health(timeout=1.0):
                _reset_probe(True)
                return True
            if _process.poll() is not None:
                break
            time.sleep(0.5)
        _reset_probe(False)
        return False


def stop() -> None:
    """Detiene el servidor solo si esta instancia lo arranco."""
    global _process, _owned
    with _lock:
        process = _process
        owned = _owned
        _process = None
        _owned = False
    if owned and process is not None and process.poll() is None:
        try:
            process.terminate()
            process.wait(timeout=5)
        except Exception:
            try:
                process.kill()
            except Exception:
                pass
    _close_logs()
    _reset_probe(False)


def status() -> dict:
    return {
        "installed": installed(),
        "ready": probe(ttl=2.0),
        "url": config.LOCAL_AI_URL,
        "model": config.LOCAL_AI_MODEL,
    }
