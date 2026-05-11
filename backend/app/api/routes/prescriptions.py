"""
Prescription PDF generation & template management API.
"""
from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from fastapi.responses import Response
from app.services.supabase_client import get_supabase
import logging

try:
    from fpdf import FPDF
except ImportError:
    FPDF = None

logger = logging.getLogger(__name__)
router = APIRouter()


def _sanitize_for_pdf(text: str) -> str:
    """Replace non-latin-1 characters with safe ASCII equivalents for fpdf."""
    if not text:
        return ""
    replacements = {
        "\u2014": "-",   # em-dash
        "\u2013": "-",   # en-dash
        "\u2018": "'",   # left single quote
        "\u2019": "'",   # right single quote
        "\u201c": '"',   # left double quote
        "\u201d": '"',   # right double quote
        "\u2026": "...", # ellipsis
        "\u2022": "*",   # bullet
    }
    for k, v in replacements.items():
        text = text.replace(k, v)
    # Final fallback: encode to latin-1, replacing anything we missed
    return text.encode("latin-1", errors="replace").decode("latin-1")


def _get_active_template_info(sb) -> dict:
    """Fetch active template from DB. Returns dict with hospital_name, description, file_name."""
    try:
        result = sb.table("prescription_templates").select("*").eq("is_active", True).limit(1).execute()
        if result.data:
            tpl = result.data[0]
            # Prefer the dedicated hospital_name column; fall back to parsing file_name
            hospital_name = (tpl.get("hospital_name") or "").strip()
            if not hospital_name:
                hospital_name = (
                    tpl.get("file_name", "")
                    .replace(".pdf", "").replace("_template", "").replace("_", " ").upper()
                )
            return {
                "hospital_name": hospital_name or tpl.get("name", "General Hospital").upper(),
                "template_name": tpl.get("name", ""),
                "description": tpl.get("description", ""),
                "template_id": tpl.get("id"),
            }
    except Exception as e:
        logger.warning(f"[Prescriptions] Could not fetch active template: {e}")
    return {
        "hospital_name": "GENERAL HOSPITAL",
        "template_name": "Default",
        "description": "",
        "template_id": None,
    }


@router.get("/{prescription_id}/pdf", tags=["Prescriptions"])
def generate_prescription_pdf(prescription_id: str):
    """Fetch a prescription from DB and generate a downloadable PDF using the active template branding."""
    if FPDF is None:
        raise HTTPException(status_code=500, detail="fpdf library is not installed.")

    sb = get_supabase()

    # Fetch prescription
    result = sb.table("prescriptions").select("*").eq("prescription_id", prescription_id).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail=f"Prescription {prescription_id} not found")
    rx = result.data[0]

    # Fetch active template branding
    tpl = _get_active_template_info(sb)
    hospital_name = tpl["hospital_name"]
    logger.info(f"[Prescriptions] Generating PDF for {prescription_id} using template: {tpl['template_name']} ({hospital_name})")

    # ── Build PDF ─────────────────────────────────────────────────────────────
    pdf = FPDF()
    pdf.add_page()

    # Hospital Header — uses active template name
    pdf.set_font("Arial", "B", 22)
    pdf.cell(190, 18, hospital_name, 0, 1, "C")
    pdf.set_font("Arial", "I", 10)
    pdf.cell(190, 8, _sanitize_for_pdf(tpl["description"] or "Department of Medicine"), 0, 1, "C")
    pdf.line(10, pdf.get_y(), 200, pdf.get_y())

    pdf.ln(12)
    pdf.set_font("Arial", "B", 14)
    pdf.cell(190, 10, "PRESCRIPTION", 0, 1, "C")

    # Patient info
    pdf.ln(8)
    pdf.set_font("Arial", "", 12)
    pdf.cell(95, 8, f"Patient ID   : {rx.get('patient_id', 'N/A')}", 0, 0)
    pdf.cell(95, 8, f"Date : {str(rx.get('created_at', ''))[:10]}", 0, 1)
    pdf.cell(95, 8, f"Prescription : {rx.get('prescription_id', 'N/A')}", 0, 0)
    pdf.cell(95, 8, f"Encounter : {rx.get('encounter_id') or 'N/A'}", 0, 1)

    # Rx symbol
    pdf.ln(12)
    pdf.set_font("Arial", "B", 24)
    pdf.cell(20, 10, "Rx", 0, 1)
    pdf.ln(4)

    # Medicines
    medicines = rx.get("medicines", [])
    for i, med in enumerate(medicines, 1):
        pdf.set_font("Arial", "B", 12)
        pdf.cell(190, 8, _sanitize_for_pdf(f"{i}. {med.get('name', 'Unknown')}"), 0, 1)
        pdf.set_font("Arial", "", 11)
        pdf.cell(190, 7, _sanitize_for_pdf(f"    Dosage: {med.get('dosage', '')}  |  Frequency: {med.get('cycle', '')}"), 0, 1)
        pdf.cell(190, 7, _sanitize_for_pdf(f"    Duration: {med.get('duration', '')}  |  Instructions: {med.get('with_food', '')}"), 0, 1)
        pdf.ln(3)

    # Notes
    notes = rx.get("notes")
    if notes:
        pdf.ln(8)
        pdf.set_font("Arial", "B", 12)
        pdf.cell(190, 8, "Special Instructions:", 0, 1)
        pdf.set_font("Arial", "", 11)
        pdf.multi_cell(190, 7, _sanitize_for_pdf(notes))

    # Signature block
    pdf.ln(30)
    pdf.set_font("Arial", "", 12)
    pdf.cell(120, 8, "", 0, 0)
    pdf.cell(70, 8, "________________________", 0, 1, "C")
    pdf.cell(120, 8, "", 0, 0)
    pdf.cell(70, 8, "Doctor Name & Signature", 0, 1, "C")

    # Footer with hospital name
    pdf.ln(10)
    pdf.set_font("Arial", "I", 8)
    pdf.cell(190, 6, _sanitize_for_pdf(f"{hospital_name} - This is a computer-generated prescription."), 0, 1, "C")

    # Return as PDF response
    pdf_bytes = pdf.output(dest="S").encode("latin-1")

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'inline; filename="prescription_{prescription_id}.pdf"'
        },
    )


@router.get("/", tags=["Prescriptions"])
def list_prescriptions(patient_id: str = None):
    """List prescriptions, optionally filtered by patient_id."""
    sb = get_supabase()
    query = sb.table("prescriptions").select("*").order("created_at", desc=True).limit(20)
    if patient_id:
        query = query.eq("patient_id", patient_id)
    result = query.execute()
    return {"prescriptions": result.data or []}


# ── Template Management ───────────────────────────────────────────────────────

@router.get("/templates/list", tags=["Prescriptions"])
def list_templates():
    """List all prescription templates."""
    sb = get_supabase()
    result = sb.table("prescription_templates").select("*").order("created_at", desc=True).execute()
    return {"templates": result.data or []}


@router.post("/templates/upload", tags=["Prescriptions"])
async def upload_template(
    file: UploadFile = File(...),
    name: str = Form(...),
    hospital_name: str = Form(""),
    description: str = Form(""),
    includes: str = Form(""),
):
    """Upload a PDF template to Supabase storage and track in DB."""
    import uuid

    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted.")

    sb = get_supabase()
    file_bytes = await file.read()
    file_size_mb = f"{len(file_bytes) / 1024 / 1024:.1f} MB"

    # Upload to Supabase Storage
    storage_path = f"templates/{uuid.uuid4().hex[:8]}_{file.filename}"
    try:
        sb.storage.from_("prescription-templates").upload(
            storage_path,
            file_bytes,
            {"content-type": "application/pdf"},
        )
    except Exception as e:
        logger.error(f"[Templates] Storage upload failed: {e}")
        raise HTTPException(status_code=500, detail=f"File upload failed: {e}")

    # Build public URL
    file_url = f"https://kwwepxwosffeppjdkoaj.supabase.co/storage/v1/object/public/prescription-templates/{storage_path}"

    # Parse includes
    includes_list = [s.strip() for s in includes.split(",") if s.strip()] if includes else []

    # Insert metadata into DB
    tpl_id = f"tpl-{uuid.uuid4().hex[:8]}"
    # Derive hospital_name from explicit input, or fall back to parsing file name
    resolved_hospital = (hospital_name or "").strip().upper() or (
        file.filename.replace(".pdf", "").replace("_template", "").replace("_", " ").upper()
    )
    try:
        sb.table("prescription_templates").insert({
            "id": tpl_id,
            "name": name,
            "hospital_name": resolved_hospital,
            "description": description,
            "file_name": file.filename,
            "file_url": file_url,
            "file_size": file_size_mb,
            "pages": 1,
            "includes": includes_list,
            "is_active": False,
        }).execute()
    except Exception as e:
        logger.error(f"[Templates] DB insert failed: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to save template metadata: {e}")

    return {"status": "success", "template_id": tpl_id, "file_url": file_url}


@router.post("/templates/{template_id}/activate", tags=["Prescriptions"])
def activate_template(template_id: str):
    """Set a template as the active one (deactivates all others)."""
    sb = get_supabase()
    # Deactivate all
    sb.table("prescription_templates").update({"is_active": False}).neq("id", "").execute()
    # Activate selected
    sb.table("prescription_templates").update({"is_active": True}).eq("id", template_id).execute()
    return {"status": "success", "active_template": template_id}


@router.delete("/templates/{template_id}", tags=["Prescriptions"])
def delete_template(template_id: str):
    """Delete a template."""
    sb = get_supabase()
    sb.table("prescription_templates").delete().eq("id", template_id).execute()
    return {"status": "deleted", "template_id": template_id}

