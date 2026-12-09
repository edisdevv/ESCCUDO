"""Prueba rápida end-to-end sin servidor: detección + OCR + redacción."""
from __future__ import annotations

import io
import os
import sys
from pathlib import Path

# El selftest valida la deteccion local de forma determinista (sin red).
os.environ["ESCCUDO_AI"] = "0"

import pymupdf as fitz
from PIL import Image, ImageDraw, ImageFont, ImageStat

from app import pipeline
from app.detectors import detect

SAMPLE_TEXT = (
    "Hola, mi RUT es 12.345.678-5, mi correo juan.perez@example.com "
    "y mi telefono es +56 9 1234 5678. Pago con la tarjeta 4111 1111 1111 1111. "
    "Mi IP local es 192.168.0.15."
)
EXPECTED = {"rut", "email", "phone", "card", "ip"}

NAME_ADDRESS_TEXT = (
    "Mi nombre es Maria Gonzalez y vivo en Avenida Siempre Viva 742, Santiago."
)


def _font(size: int) -> ImageFont.FreeTypeFont:
    for candidate in (
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\calibri.ttf",
    ):
        if Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default()


def make_sample_image() -> bytes:
    image = Image.new("RGB", (980, 360), "white")
    draw = ImageDraw.Draw(image)
    font = _font(34)
    lines = [
        "RUT: 12.345.678-5",
        "Correo: juan.perez@example.com",
        "Telefono: +56 9 1234 5678",
        "Tarjeta: 4111 1111 1111 1111",
        "IP: 192.168.0.15",
    ]
    y = 30
    for line in lines:
        draw.text((40, y), line, fill="black", font=font)
        y += 62
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


TABLE_NAMES = [
    "Camila Andrea Rojas Fuentes",
    "Matías Ignacio Soto Barrientos",
    "Valentina Paz Muñoz Cárdenas",
    "Sebastián Alonso Pérez Tapia",
]


def make_table_pdf() -> bytes:
    """PDF tipo tabla: cada nombre ocupa dos renglones (nombre + apellido)."""
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((60, 80), "Registro de clientes", fontsize=16)
    y = 120
    for index, full_name in enumerate(TABLE_NAMES):
        parts = full_name.split()
        first_line = " ".join(parts[:-1])
        last_line = parts[-1]
        page.insert_text((60, y), first_line, fontsize=12)
        page.insert_text((60, y + 18), last_line, fontsize=12)
        page.insert_text((260, y), f"12.345.67{index}-5", fontsize=12)
        y += 54
    data = doc.tobytes()
    doc.close()
    return data


def make_text_pdf() -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 100), "RUT: 12.345.678-5", fontsize=16)
    page.insert_text((72, 140), "Correo: juan.perez@example.com", fontsize=16)
    page.insert_text((72, 180), "Gracias por su preferencia.", fontsize=16)
    data = doc.tobytes()
    doc.close()
    return data


def _mean_brightness(image: Image.Image, box: dict) -> float:
    crop = image.crop((box["x"], box["y"], box["x"] + box["w"], box["y"] + box["h"]))
    return ImageStat.Stat(crop.convert("L")).mean[0]


def main() -> int:
    out_dir = Path(__file__).parent / "_selftest_out"
    out_dir.mkdir(exist_ok=True)

    print("== 1) Detección sobre texto ==")
    types = {m.type for m in detect(SAMPLE_TEXT)}
    for match in detect(SAMPLE_TEXT):
        print(f"  - {match.type:6} -> {match.value}")
    if not EXPECTED.issubset(types):
        print(f"  FALLO: faltan tipos {EXPECTED - types}")
        return 1

    print("\n== 1b) Nombres y direcciones ==")
    na_matches = detect(NAME_ADDRESS_TEXT)
    na_types = {m.type for m in na_matches}
    for match in na_matches:
        if match.type in ("name", "address"):
            print(f"  - {match.type:7} -> {match.value}")
    if "name" not in na_types:
        print("  AVISO: no se detectó nombre (¿modelo spaCy ausente?)")
    if "address" not in na_types:
        print("  AVISO: no se detectó dirección")

    print("\n== 2) Texto: scan + redacción ==")
    text_scan = pipeline.scan_text(SAMPLE_TEXT)
    ids = [f["id"] for f in text_scan["findings"]]
    redacted_text = pipeline.redact(text_scan["document_id"], ids, "black")["bytes"].decode("utf-8")
    print("  " + redacted_text)
    if "12.345.678-5" in redacted_text or "juan.perez@example.com" in redacted_text:
        print("  FALLO: quedaron datos sin censurar")
        return 1

    print("\n== 2b) Tabla: nombres partidos en dos renglones ==")
    table_bytes = make_table_pdf()
    (out_dir / "tabla.pdf").write_bytes(table_bytes)
    table_scan = pipeline.scan_pdf(table_bytes, "tabla.pdf")
    table_names = [f["value"] for f in table_scan["findings"] if f["type"] == "name"]
    for expected_name in TABLE_NAMES:
        found = expected_name in table_names
        print(f"  - {expected_name}: {'OK' if found else 'FALTA'}")
    missing_names = [n for n in TABLE_NAMES if n not in table_names]
    table_ids = [f["id"] for f in table_scan["findings"]]
    table_result = pipeline.redact(table_scan["document_id"], table_ids, "black")
    (out_dir / "tabla_censurada.pdf").write_bytes(table_result["bytes"])
    table_check = fitz.open(stream=table_result["bytes"], filetype="pdf")
    table_remaining = "\n".join(page.get_text() for page in table_check)
    table_check.close()
    leftovers = [n for n in TABLE_NAMES if n in table_remaining]
    if missing_names or leftovers:
        print(f"  FALLO: nombres no detectados={missing_names} sin censurar={leftovers}")
    else:
        print("  -> todos los nombres detectados y censurados")

    print("\n== 3) Imagen: OCR + scan + redacción ==")
    image_bytes = make_sample_image()
    (out_dir / "entrada.png").write_bytes(image_bytes)
    image_scan = pipeline.scan_image(image_bytes, "entrada.png")
    found = {f["type"] for f in image_scan["findings"]}
    print(f"  kind={image_scan['kind']} findings={len(image_scan['findings'])} tipos={sorted(found)}")
    ids = [f["id"] for f in image_scan["findings"]]
    img_result = pipeline.redact(image_scan["document_id"], ids, "black")
    out_png = out_dir / "salida_censurada.png"
    out_png.write_bytes(img_result["bytes"])

    original = Image.open(out_dir / "entrada.png")
    censored = Image.open(out_png)
    all_dark = True
    for finding in image_scan["findings"]:
        if not finding["bbox"]:
            continue
        before = _mean_brightness(original, finding["bbox"])
        after = _mean_brightness(censored, finding["bbox"])
        if after >= 20:
            all_dark = False
        print(f"    {finding['type']:6} brillo {before:5.1f} -> {after:5.1f}")
    print("  ->", "TODO CENSURADO" if all_dark else "HAY ZONA SIN CENSURAR", f"({out_png.name})")

    print("\n== 4) PDF con capa de texto (redacción real) ==")
    pdf_bytes = make_text_pdf()
    (out_dir / "texto.pdf").write_bytes(pdf_bytes)
    pdf_scan = pipeline.scan_pdf(pdf_bytes, "texto.pdf")
    print(f"  kind={pdf_scan['kind']} modo={pdf_scan['pdf_mode']} findings={len(pdf_scan['findings'])}")
    for finding in pdf_scan["findings"]:
        print(f"    {finding['type']:6} -> {finding['value']!r}")
    ids = [f["id"] for f in pdf_scan["findings"]]
    pdf_result = pipeline.redact(pdf_scan["document_id"], ids, "black")
    out_pdf = out_dir / "texto_censurado.pdf"
    out_pdf.write_bytes(pdf_result["bytes"])
    check = fitz.open(str(out_pdf))
    remaining = "\n".join(page.get_text() for page in check)
    check.close()
    leak = "12.345.678-5" in remaining or "juan.perez@example.com" in remaining
    print(f"  texto restante: {remaining.strip()!r}")
    print("  ->", "FALLO: aun hay datos" if leak else "PDF REALMENTE REDACTADO")

    ok = all_dark and not leak and not missing_names and not leftovers
    print("\n" + ("OK: prueba completada." if ok else "REVISAR: alguna sección falló."))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
