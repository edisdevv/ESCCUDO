# ESCCUDO

Detecta y **censura datos sensibles** en imágenes, PDFs y texto **antes de que los compartas**.
Todo se procesa **100% en tu equipo**: no se envía nada a la nube y no necesitas ninguna API de IA.

## Qué hace

1. Le pasas una **imagen**, un **PDF** o **pegas un texto**.
2. La app lo escanea (OCR si es imagen/PDF) y detecta datos sensibles.
3. Te muestra **dónde** están, **por qué** son sensibles y su nivel de riesgo.
4. Te deja **descargar el documento con esa información tapada** (bloque negro o pixelado).

## Qué detecta

| Tipo | Cómo |
|---|---|
| **RUT** (Chile) | Patrón + validación **módulo 11** |
| **Correo electrónico** | Regex |
| **Teléfono** | Patrones Chile (+56 9…, +56 2…) + validación `phonenumbers` para internacionales |
| **Tarjeta bancaria** | Patrón + validación **Luhn** |
| **Dirección IP** | Regex IPv4 validada |
| **Nombre** (personas) | **NER local** (spaCy `es_core_news_sm`) + reglas de contexto ("mi nombre es", "Sr./Sra.", etc.) |
| **Dirección** | Reglas de vías (Calle, Av., Pasaje, Camino…) + entidades `LOC` del NER |

Cada hallazgo incluye una explicación de por qué es sensible y una severidad (alta/media/baja).
Si el modelo de spaCy no está instalado, la app sigue funcionando: los nombres/direcciones se
detectan solo por reglas.

## Requisitos

- **Python 3.10+**
- **Tesseract OCR** (motor de OCR). En Windows:
  ```powershell
  winget install UB-Mannheim.TesseractOCR
  ```
- Los modelos de idioma de OCR (`eng` y `spa`) ya están en `backend/tessdata/`.
- Para la detección de **nombres** se usa el modelo NER de spaCy en español:
  ```powershell
  python -m spacy download es_core_news_sm
  ```
  `run.ps1` lo descarga automáticamente si falta. Sin él, la app igual funciona (solo reglas).

## Cómo ejecutar

Desde la carpeta del proyecto:

```powershell
.\run.ps1
```

Abre **http://127.0.0.1:8000**. El script crea el entorno virtual e instala dependencias la primera vez.

Instalación manual:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:TESSDATA_PREFIX = "$PWD\backend\tessdata"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

## Cómo funciona (pipeline)

```
archivo/texto
   │
   ├─ imagen ──► OCR (Tesseract) ─┐
   ├─ PDF ────► rasteriza ─► OCR ─┤
   └─ texto ──────────────────────┤
                                   ▼
                     detección de datos sensibles
                     (RUT/Luhn/email/teléfono/IP)
                                   ▼
             hallazgos + cajas (bounding boxes) + explicación
                                   ▼
                 censura (bloque negro/pixelado) y descarga
```

- El OCR devuelve **coordenadas** de cada palabra; se mapean a cada hallazgo para censurar **la zona exacta**.
- El OCR invierte automáticamente imágenes oscuras (capturas en modo oscuro) sin alterar coordenadas.
- **PDFs con texto seleccionable**: se aplica **redacción real** (PyMuPDF borra el texto y lo tapa), conservando el resto del documento.
- **PDFs escaneados** (solo imagen): se rasterizan, se censura cada página y se reconstruye el PDF (elimina capas de texto ocultas).

## Estructura

```
ESCCUDO/
├─ backend/
│  ├─ app/
│  │  ├─ main.py        # API FastAPI + servido del frontend
│  │  ├─ config.py      # rutas, Tesseract, límites
│  │  ├─ detectors.py   # RUT, Luhn, email, teléfono, IP
│  │  ├─ ocr.py         # OCR con bounding boxes
│  │  ├─ redact.py      # censura de imagen/texto y PDF
│  │  └─ pipeline.py    # orquesta escaneo y redacción
│  ├─ tessdata/         # modelos eng + spa
│  └─ selftest.py       # prueba end-to-end (texto + imagen)
├─ frontend/            # UI (HTML/CSS/JS, sin build)
├─ requirements.txt
└─ run.ps1
```

## Prueba rápida

```powershell
cd backend
..\.venv\Scripts\python.exe selftest.py
```

Genera una imagen de ejemplo, la escanea, censura y guarda el resultado en `backend/_selftest_out/`.

## Privacidad y límites

- **Todo es local**: sin subida a servicios externos ni API keys.
- Es un **asistente**, no una garantía. Las reglas y el OCR pueden tener falsos positivos/negativos
  (fotos borrosas, texto muy pequeño, nombres/direcciones que no se detectan por reglas).
- **Revisa siempre** los hallazgos antes de compartir.

## Próximos pasos (roadmap)

- Metadatos (EXIF/GPS) como dato sensible.
- Soporte de más países en teléfonos.
- Ajuste fino de confianza/umbral del NER para reducir falsos positivos.
- Más tipos: cuentas bancarias (CLABE/CBU/IBAN), patentes de vehículos.
- Suite de tests automatizados (pytest) y CI.
