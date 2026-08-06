#!/usr/bin/env python3
"""Build the unofficial Chinese bilingual PDF from rendered paper pages."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import re
from pathlib import Path

from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

EXPECTED_PAGES = 127
EXPECTED_B64_SHA256 = "d646c0c7547ca559c63b069238ff35689210fdb6d80469cd07ed63807e26c0ff"
BASE64_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/="

ROOT = Path(__file__).resolve().parents[1]
CHUNKS_DIR = ROOT / "translations" / "chunks"
FIXED_DIR = ROOT / "translations" / "chunks_fixed"
RENDERS_DIR = ROOT / "build" / "renders"
OUTPUT = ROOT / "papers" / "Wang-Zahl-Kakeya-3D-Chinese-Bilingual.pdf"


def recover_missing_character(parts: list[str], damaged_index: int) -> str:
    """Recover one missing Base64 character using the known complete SHA-256."""
    damaged = parts[damaged_index]
    prefix = "".join(parts[:damaged_index])
    suffix = "".join(parts[damaged_index + 1 :])

    if len(damaged) != 5999:
        raise RuntimeError(
            f"Expected a 5,999-character damaged segment, found {len(damaged)}"
        )

    prefix_hasher = hashlib.sha256(prefix.encode("ascii"))
    suffix_bytes = suffix.encode("ascii")

    for position in range(len(damaged) + 1):
        remainder = damaged[position:].encode("ascii") + suffix_bytes
        for character in BASE64_ALPHABET:
            candidate_hasher = prefix_hasher.copy()
            candidate_hasher.update(character.encode("ascii"))
            candidate_hasher.update(remainder)
            if candidate_hasher.hexdigest() == EXPECTED_B64_SHA256:
                repaired = damaged[:position] + character + damaged[position:]
                print(
                    "Recovered missing Base64 character "
                    f"{character!r} at damaged-segment offset {position}."
                )
                return prefix + repaired + suffix

        if position < len(damaged):
            prefix_hasher.update(damaged[position].encode("ascii"))

    raise RuntimeError("Could not recover the missing Base64 character")


def load_translations() -> dict[str, str]:
    chunk_paths = [
        CHUNKS_DIR / "chunk_00.b64",
        CHUNKS_DIR / "chunk_01.b64",
        CHUNKS_DIR / "chunk_02.b64",
        CHUNKS_DIR / "chunk_03.b64",
        FIXED_DIR / "chunk_04_part_0.b64",
        FIXED_DIR / "chunk_04_part_1.b64",
        FIXED_DIR / "chunk_04_part_2.b64",
        CHUNKS_DIR / "chunk_05.b64",
        CHUNKS_DIR / "chunk_06.b64",
    ]
    missing = [str(path) for path in chunk_paths if not path.exists()]
    if missing:
        raise RuntimeError(f"Missing translation data files: {missing}")

    parts = [path.read_text(encoding="utf-8").strip() for path in chunk_paths]
    encoded = "".join(parts)
    digest = hashlib.sha256(encoded.encode("ascii")).hexdigest()

    if digest != EXPECTED_B64_SHA256:
        encoded = recover_missing_character(parts, damaged_index=6)
        digest = hashlib.sha256(encoded.encode("ascii")).hexdigest()

    if digest != EXPECTED_B64_SHA256:
        raise RuntimeError(f"Translation data checksum mismatch: {digest}")

    payload = gzip.decompress(base64.b64decode(encoded))
    translations = json.loads(payload.decode("utf-8"))
    if len(translations) != EXPECTED_PAGES:
        raise RuntimeError(f"Expected {EXPECTED_PAGES} translations, found {len(translations)}")
    return translations


def find_render(page_number: int) -> Path:
    candidates = (
        RENDERS_DIR / f"page-{page_number:03d}.jpg",
        RENDERS_DIR / f"page-{page_number:03d}.png",
        RENDERS_DIR / f"page-{page_number}.jpg",
        RENDERS_DIR / f"page-{page_number}.png",
    )
    for candidate in candidates:
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"Rendered image for page {page_number} was not found")


def html_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_pdf(translations: dict[str, str]) -> None:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))

    page_width, page_height = landscape(A4)
    margin = 18
    gap = 14
    left_width = (page_width - 2 * margin - gap) * 0.49
    right_x = margin + left_width + gap
    right_width = page_width - margin - right_x
    header_height = 20
    bottom = 18
    text_height = page_height - margin - bottom - header_height

    doc = canvas.Canvas(str(OUTPUT), pagesize=(page_width, page_height), pageCompression=1)
    doc.setTitle(
        "Volume Estimates for Unions of Convex Sets, and the Kakeya Set "
        "Conjecture in Three Dimensions — 中文对照译本"
    )
    doc.setAuthor("Hong Wang; Joshua Zahl（非官方 AI 辅助中文译本）")
    doc.setSubject("三维挂谷猜想论文英文原文与中文逐页对照")

    font_sizes = (8.5, 8.2, 8.0, 7.8, 7.5, 7.2, 6.9, 6.6, 6.3, 6.0, 5.6)

    for page_number in range(1, EXPECTED_PAGES + 1):
        doc.setFont("STSong-Light", 9)
        doc.drawString(margin, page_height - margin + 1, f"英文原文第 {page_number} 页")
        doc.drawString(right_x, page_height - margin + 1, "中文翻译（非官方 AI 辅助译本）")
        doc.setStrokeColorRGB(0.70, 0.70, 0.70)
        doc.line(margin, page_height - margin - 3, page_width - margin, page_height - margin - 3)

        image_path = find_render(page_number)
        image = ImageReader(str(image_path))
        image_width, image_height = image.getSize()
        scale = min(left_width / image_width, text_height / image_height)
        draw_width = image_width * scale
        draw_height = image_height * scale
        image_x = margin + (left_width - draw_width) / 2
        image_y = bottom + (text_height - draw_height) / 2
        doc.drawImage(
            image,
            image_x,
            image_y,
            draw_width,
            draw_height,
            preserveAspectRatio=True,
            mask="auto",
        )
        doc.setStrokeColorRGB(0.85, 0.85, 0.85)
        doc.rect(margin, bottom, left_width, text_height, stroke=1, fill=0)

        key = f"page_{page_number:03d}"
        source_text = translations.get(key)
        if source_text is None:
            raise RuntimeError(f"Missing translation key: {key}")

        escaped = html_escape(source_text)
        html = "<br/><br/>".join(
            re.sub(r"\n+", "<br/>", paragraph.strip())
            for paragraph in re.split(r"\n\s*\n", escaped)
            if paragraph.strip()
        )

        fitted = False
        for font_size in font_sizes:
            style = ParagraphStyle(
                name=f"zh-{font_size}",
                fontName="STSong-Light",
                fontSize=font_size,
                leading=font_size * 1.35,
                wordWrap="CJK",
                alignment=TA_LEFT,
                spaceAfter=0,
            )
            paragraph = Paragraph(html, style)
            _, paragraph_height = paragraph.wrap(right_width - 8, text_height - 6)
            if paragraph_height <= text_height - 6:
                paragraph.drawOn(
                    doc,
                    right_x + 4,
                    bottom + text_height - 3 - paragraph_height,
                )
                fitted = True
                break

        if not fitted:
            raise RuntimeError(f"Translation text did not fit on page {page_number}")

        doc.setStrokeColorRGB(0.85, 0.85, 0.85)
        doc.rect(right_x, bottom, right_width, text_height, stroke=1, fill=0)
        doc.setFont("STSong-Light", 6.5)
        doc.drawCentredString(page_width / 2, 6, f"{page_number} / {EXPECTED_PAGES}")
        doc.showPage()

    doc.save()
    if not OUTPUT.exists() or OUTPUT.stat().st_size == 0:
        raise RuntimeError("The bilingual PDF was not created")
    print(f"Created {OUTPUT} ({OUTPUT.stat().st_size:,} bytes)")


def main() -> None:
    translations = load_translations()
    build_pdf(translations)


if __name__ == "__main__":
    main()
