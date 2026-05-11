"""
template_analyzer.py

On template upload, converts the first page of the PDF to an image,
sends it to the LLM vision API (OpenRouter / Gemini Flash), and asks it
to return the exact pixel coordinates of all fillable blank fields.

The result is stored as `field_coords` JSONB in the `prescription_templates` table.
On PDF generation, these stored coords are used instead of hardcoded values,
so any uploaded template works correctly automatically.

Coordinate system returned by this module:
  - Origin: bottom-left corner of the page (standard PDF coordinate system)
  - Units: PDF points (1 pt = 1/72 inch)
  - page_width_pt / page_height_pt: actual page size
"""

import base64
import io
import json
import logging
import os

logger = logging.getLogger(__name__)

# ── LLM config (reuse existing OpenRouter low-reasoning key) ─────────────────
_OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
_VISION_MODEL   = "google/gemini-2.0-flash-lite-001"   # fast + vision capable


def _pdf_bytes_to_base64_png(pdf_bytes: bytes, dpi: int = 150) -> str | None:
    """
    Convert first page of PDF to a base64-encoded PNG string.
    Uses PyMuPDF (pymupdf) — self-contained, no system poppler/pdftoppm needed.
    """
    try:
        import fitz  # PyMuPDF
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        page = doc[0]
        zoom = dpi / 72.0
        mat = fitz.Matrix(zoom, zoom)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        png_bytes = pix.tobytes("png")
        doc.close()
        return base64.b64encode(png_bytes).decode("utf-8")
    except Exception as e:
        logger.warning(f"[TemplateAnalyzer] PDF-to-image failed: {e}")
        return None


_COORD_PROMPT = """You are analyzing a medical prescription PDF template.
This template has pre-printed labels with blank lines/spaces where data will be filled in.

Your task: identify the exact coordinates of every fillable blank field on this form.

IMPORTANT rules:
1. Use PDF coordinate system: origin at BOTTOM-LEFT corner of the page.
2. Units are PDF points (pt). Standard A4 page = 595.28 wide x 841.89 tall.
3. Report the coordinate of the START of the blank line (where text should begin).
4. For medicine slots, report each numbered slot separately (1, 2, 3 ...).
5. Return ONLY valid JSON, no explanation, no markdown fences.

Fields to find (use these exact key names):
- patient_name: where patient name goes
- patient_id: where patient ID / registration number goes
- date: where the date goes
- age_sex: where age and sex / gender goes (if present)
- diagnosis: where diagnosis goes (if present)
- medicine_slots: array of positions for each numbered medicine line [{x, y}, ...]
- doctor_signature: where doctor signature line starts
- notes: where special instructions / notes go (if present, else omit)

Return this exact JSON shape (omit fields not found in the template):
{
  "page_width_pt": 595.28,
  "page_height_pt": 841.89,
  "fields": {
    "patient_name": {"x": 0, "y": 0},
    "patient_id": {"x": 0, "y": 0},
    "date": {"x": 0, "y": 0},
    "age_sex": {"x": 0, "y": 0},
    "diagnosis": {"x": 0, "y": 0},
    "notes": {"x": 0, "y": 0},
    "doctor_signature": {"x": 0, "y": 0}
  },
  "medicine_slots": [
    {"x": 0, "y": 0},
    {"x": 0, "y": 0}
  ]
}"""


def detect_field_coords(pdf_bytes: bytes, api_key: str) -> dict | None:
    """
    Send the first page of the template PDF to the LLM vision model.
    Returns a dict with field_coords structure, or None on failure.
    """
    try:
        import requests as _req
    except ImportError:
        logger.error("[TemplateAnalyzer] requests library not available")
        return None

    # 1. Convert PDF page to base64 image
    b64_img = _pdf_bytes_to_base64_png(pdf_bytes)
    if not b64_img:
        logger.warning("[TemplateAnalyzer] Could not convert PDF to image — skipping coord detection")
        return None

    # 2. Also extract text positions using pypdf for calibration context
    page_w, page_h = 595.28, 841.89
    text_context = ""
    try:
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(pdf_bytes))
        page = reader.pages[0]
        mb = page.mediabox
        page_w = float(mb.width)
        page_h = float(mb.height)
        texts = []
        def _visitor(text, cm, tm, fd, fs):
            if text.strip():
                texts.append(f"  '{text.strip()[:40]}' at x={tm[4]:.0f} y={tm[5]:.0f} size={fs:.0f}")
        page.extract_text(visitor_text=_visitor)
        text_context = f"\n\nFor reference, pypdf detected these text elements (x,y in pt from bottom-left):\n" + "\n".join(texts[:40])
    except Exception as e:
        logger.warning(f"[TemplateAnalyzer] pypdf text extraction failed: {e}")

    # 3. Call LLM vision API
    payload = {
        "model": _VISION_MODEL,
        "max_tokens": 1000,
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{b64_img}"},
                    },
                    {
                        "type": "text",
                        "text": _COORD_PROMPT + text_context,
                    },
                ],
            }
        ],
    }

    try:
        resp = _req.post(
            _OPENROUTER_URL,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://clinical-workflow.local",
            },
            json=payload,
            timeout=30,
        )
        resp.raise_for_status()
        raw = resp.json()["choices"][0]["message"]["content"].strip()
        logger.info(f"[TemplateAnalyzer] LLM raw response (first 300 chars): {raw[:300]}")

        # Strip markdown fences if model added them
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]

        coords = json.loads(raw)
        # Inject actual page dimensions from pypdf (more reliable than LLM guess)
        coords["page_width_pt"]  = page_w
        coords["page_height_pt"] = page_h
        logger.info(f"[TemplateAnalyzer] Detected {len(coords.get('fields', {}))} fields, "
                    f"{len(coords.get('medicine_slots', []))} medicine slots")
        return coords

    except Exception as e:
        logger.error(f"[TemplateAnalyzer] LLM call or JSON parse failed: {e}")
        return None


def pt_to_mm_from_top(y_pt: float, page_height_pt: float) -> float:
    """Convert PDF point y (bottom-left origin) to mm from top of page."""
    return (page_height_pt - y_pt) * 25.4 / 72


def pt_x_to_mm(x_pt: float) -> float:
    """Convert PDF point x to mm."""
    return x_pt * 25.4 / 72
