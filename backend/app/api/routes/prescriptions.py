"""
Prescription PDF generation & template management API.

Template-first, LLM-coord strategy:
  Upload:   PDF → image → LLM vision → field coords stored in DB (once, per template)
  Generate: fetch stored coords → stamp data at exact positions → merge with template PDF
  Fallback: if no coords / template unavailable → standalone styled PDF
"""

from fastapi import APIRouter, HTTPException, UploadFile, File, Form, BackgroundTasks
from fastapi.responses import Response
from app.services.supabase_client import get_supabase
import io
import logging
import os

try:
    from fpdf import FPDF
except ImportError:
    FPDF = None

try:
    from pypdf import PdfReader, PdfWriter
    _PYPDF_OK = True
except ImportError:
    _PYPDF_OK = False

try:
    import requests as _req
    _REQUESTS_OK = True
except ImportError:
    _REQUESTS_OK = False

logger = logging.getLogger(__name__)
router = APIRouter()


# ── Sanitize text for fpdf ────────────────────────────────────────────────────
def _s(text) -> str:
    if not text:
        return ""
    text = str(text)
    for k, v in {"\u2014":"-","\u2013":"-","\u2018":"'","\u2019":"'",
                 "\u201c":'"',"\u201d":'"',"\u2026":"...","\u2022":"*"}.items():
        text = text.replace(k, v)
    return text.encode("latin-1", errors="replace").decode("latin-1")


# ── Coord conversion helpers ──────────────────────────────────────────────────
def _y_mm(y_pt: float, page_h_pt: float) -> float:
    """PDF point y (bottom-left) → mm from top of page."""
    return (page_h_pt - y_pt) * 25.4 / 72

def _x_mm(x_pt: float) -> float:
    return x_pt * 25.4 / 72


# ── Fetch active template ─────────────────────────────────────────────────────
def _get_active_template(sb) -> dict:
    try:
        r = sb.table("prescription_templates").select("*").eq("is_active", True).limit(1).execute()
        if r.data:
            t = r.data[0]
            hospital = (t.get("hospital_name") or "").strip().upper() or (
                t.get("file_name","").replace(".pdf","").replace("_"," ").upper()
            )
            return {
                "hospital_name": hospital or "GENERAL HOSPITAL",
                "template_name": t.get("name",""),
                "description":   t.get("description","") or "",
                "template_id":   t.get("id"),
                "file_url":      t.get("file_url",""),
                "field_coords":  t.get("field_coords"),   # None if not yet detected
            }
    except Exception as e:
        logger.warning(f"[Prescriptions] template fetch: {e}")
    return {"hospital_name":"GENERAL HOSPITAL","template_name":"Default",
            "description":"","template_id":None,"file_url":"","field_coords":None}


def _download_template(file_url: str) -> bytes | None:
    if not _REQUESTS_OK or not file_url:
        return None
    try:
        r = _req.get(file_url, timeout=10)
        r.raise_for_status()
        return r.content
    except Exception as e:
        logger.warning(f"[Prescriptions] template download: {e}")
        return None


# ── Data overlay using LLM-detected coordinates ───────────────────────────────
def _build_coord_overlay(rx: dict, coords: dict) -> bytes:
    """
    Stamp only data values at the positions returned by the LLM analyzer.
    Nothing else is drawn — labels, boxes, header are already in the template.
    """
    page_h = coords.get("page_height_pt", 841.89)
    fields = coords.get("fields", {})
    med_slots = coords.get("medicine_slots", [])

    NAVY = (26, 66, 117)
    DARK = (20, 20, 20)
    GREY = (80, 80, 80)

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.add_page()
    pdf.set_margins(0, 0, 0)
    pdf.set_auto_page_break(False)

    def stamp(field_key: str, text: str, bold: bool = False, color: tuple = DARK, size: int = 10):
        f = fields.get(field_key)
        if not f:
            return
        x_mm = _x_mm(f["x"]) + 1   # +1mm padding after label
        y_mm = _y_mm(f["y"], page_h) - 4   # -4mm to sit on the line, not below it
        pdf.set_font("Arial", "B" if bold else "", size)
        pdf.set_text_color(*color)
        pdf.set_xy(x_mm, y_mm)
        pdf.cell(0, 5, _s(text))

    # Patient fields
    stamp("patient_name", rx.get("_patient_name") or rx.get("patient_id", "N/A"))
    stamp("patient_id",   rx.get("prescription_id", "N/A"))
    stamp("date",         str(rx.get("created_at", ""))[:10])
    stamp("age_sex",      rx.get("_age_sex", ""))
    stamp("diagnosis",    _s(str(rx.get("notes","") or rx.get("status","Active"))[:70]))

    # Medicine slots — fill up to the number of slots the template provides
    medicines = rx.get("medicines", []) or []
    for i, med in enumerate(medicines[:len(med_slots)]):
        slot = med_slots[i]
        x_mm = _x_mm(slot["x"]) + 1
        y_mm = _y_mm(slot["y"], page_h) - 4

        name = _s(med.get("name", "Unknown"))
        pdf.set_font("Arial", "B", 10)
        pdf.set_text_color(*NAVY)
        pdf.set_xy(x_mm, y_mm)
        pdf.cell(0, 5, name)

        detail = _s(
            f"{med.get('dosage','')}  "
            f"{med.get('cycle','')}  "
            f"{med.get('duration','')}  "
            f"{med.get('with_food','')}"
        ).strip()
        if detail.strip(" -|"):
            pdf.set_font("Arial", "", 8)
            pdf.set_text_color(*GREY)
            pdf.set_xy(x_mm, y_mm + 5)
            pdf.cell(0, 4, detail)

    return pdf.output(dest="S").encode("latin-1")


def _build_overflow_page(overflow_meds: list, tpl: dict, page_num: int) -> bytes:
    """
    Build a styled continuation page for medicines that exceed the template's slot count.
    Header shows 'Prescription (cont.) — Page N' so it's clearly linked to the original.
    """
    hospital = tpl["hospital_name"]
    NR,NG,NB = 26,66,117
    WR,WG,WB = 255,255,255
    BR,BG,BB = 20,20,20
    GR,GG,GB = 90,90,90
    W,H,M = 210,297,14
    CW = W-M*2

    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.add_page(); pdf.set_margins(0,0,0); pdf.set_auto_page_break(False)

    # Slim navy header bar
    pdf.set_fill_color(NR,NG,NB); pdf.rect(0,0,W,22,"F")
    pdf.set_xy(0,5); pdf.set_text_color(WR,WG,WB); pdf.set_font("Arial","B",14)
    pdf.cell(W,6,_s(hospital),0,1,"C")
    pdf.set_font("Arial","I",9); pdf.set_xy(0,pdf.get_y())
    pdf.cell(W,5,f"CLINICAL PRESCRIPTION (Continued — Page {page_num})",0,0,"C")

    # Medicines list starting at 25mm from top
    CY = 28
    pdf.set_draw_color(200,210,230); pdf.set_line_width(0.2)
    for i, med in enumerate(overflow_meds, 1):
        if CY > 265: break
        pdf.set_xy(M, CY); pdf.set_text_color(NR,NG,NB); pdf.set_font("Arial","B",11)
        pdf.cell(CW, 6, f"{i}.  {_s(med.get('name','Unknown'))}", 0, 1)
        CY = pdf.get_y() + 1
        pdf.set_xy(M+7, CY); pdf.set_text_color(GR,GG,GB); pdf.set_font("Arial","",9)
        pdf.cell(CW-7, 5,
            f"Dosage:{med.get('dosage','-')}  Freq:{med.get('cycle','-')}  "
            f"Dur:{med.get('duration','-')}  {med.get('with_food','')}", 0, 1)
        CY = pdf.get_y() + 2
        pdf.line(M+4, CY, W-M-4, CY); CY += 4

    # Footer
    FH=10; FY=H-FH
    pdf.set_fill_color(NR,NG,NB); pdf.rect(0,FY,W,FH,"F")
    pdf.set_xy(0,FY+2); pdf.set_text_color(WR,WG,WB); pdf.set_font("Arial","I",8)
    pdf.cell(W,5,f"Continued — {_s(hospital)} — Computer-generated prescription",0,0,"C")

    return pdf.output(dest="S").encode("latin-1")


# ── Standalone styled fallback PDF ────────────────────────────────────────────
def _build_styled_fallback(rx: dict, tpl: dict) -> bytes:
    """Full self-contained styled PDF — used when template or coords unavailable."""
    hospital = tpl["hospital_name"]
    desc = tpl.get("description","") or ""
    NR,NG,NB = 26,66,117
    WR,WG,WB = 255,255,255
    BR,BG,BB = 20,20,20
    GR,GG,GB = 90,90,90
    LR,LG,LB = 235,242,255
    W,H,M = 210,297,14
    CW = W-M*2

    pdf = FPDF(orientation="P",unit="mm",format="A4")
    pdf.add_page(); pdf.set_margins(0,0,0); pdf.set_auto_page_break(False)

    pdf.set_fill_color(NR,NG,NB); pdf.rect(0,0,W,38,"F")
    pdf.set_xy(0,7); pdf.set_text_color(WR,WG,WB); pdf.set_font("Arial","B",22)
    pdf.cell(W,10,_s(hospital),0,1,"C")
    if desc:
        pdf.set_font("Arial","",10); pdf.set_xy(0,pdf.get_y()+1)
        pdf.cell(W,5,_s(desc),0,1,"C")
    pdf.set_draw_color(WR,WG,WB); pdf.set_line_width(0.3)
    pdf.line(M,29,W-M,29); pdf.set_font("Arial","I",8); pdf.set_xy(0,30)
    pdf.cell(W,6,f"NABH Accredited | 24/7 Emergency: 108 | Ref: {tpl.get('template_id','N/A')}",0,0,"C")

    pdf.set_xy(M,43); pdf.set_text_color(NR,NG,NB); pdf.set_font("Arial","B",15)
    pdf.cell(CW,8,"CLINICAL PRESCRIPTION",0,1,"C")
    TLY=pdf.get_y(); pdf.set_draw_color(NR,NG,NB); pdf.set_line_width(0.6)
    pdf.line(M,TLY,W-M,TLY)

    BT=TLY+4; BH=36
    pdf.set_fill_color(LR,LG,LB); pdf.set_draw_color(NR,NG,NB)
    pdf.set_line_width(0.6); pdf.rect(M,BT,CW,BH,"FD")

    def ir(label,val,x,y):
        pdf.set_xy(x,y); pdf.set_font("Arial","B",9); pdf.set_text_color(GR,GG,GB)
        pdf.cell(28,5,label,0,0); pdf.set_font("Arial","",9)
        pdf.set_text_color(BR,BG,BB); pdf.cell(60,5,_s(val),0,0)

    C1,C2=M+3,M+CW/2+2
    ir("Patient:",      rx.get("_patient_name") or rx.get("patient_id","N/A"),  C1,BT+5)
    ir("Date:",         str(rx.get("created_at",""))[:10],                      C2,BT+5)
    ir("Rx ID:",        rx.get("prescription_id","N/A"),                        C1,BT+14)
    ir("Age / Sex:",    rx.get("_age_sex","N/A"),                               C2,BT+14)
    ir("Patient ID:",   rx.get("patient_id","N/A"),                             C1,BT+23)
    ir("Status:",       str(rx.get("status","active")).upper(),                 C2,BT+23)

    RY=BT+BH+7; pdf.set_xy(M,RY); pdf.set_text_color(NR,NG,NB)
    pdf.set_font("Arial","B",30); pdf.cell(22,12,"Rx",0,0)
    SY=RY+14; pdf.set_draw_color(NR,NG,NB); pdf.set_line_width(0.5)
    pdf.line(M,SY,W-M,SY)

    meds=rx.get("medicines",[]) or []; CY=SY+5
    pdf.set_draw_color(200,210,230); pdf.set_line_width(0.2)
    for i,med in enumerate(meds,1):
        if CY>230: break
        pdf.set_xy(M,CY); pdf.set_text_color(NR,NG,NB); pdf.set_font("Arial","B",11)
        pdf.cell(CW,6,f"{i}.  {_s(med.get('name','Unknown'))}",0,1)
        CY=pdf.get_y()+1; pdf.set_xy(M+7,CY)
        pdf.set_text_color(GR,GG,GB); pdf.set_font("Arial","",9)
        pdf.cell(CW-7,5,f"Dosage:{med.get('dosage','-')}  Freq:{med.get('cycle','-')}  Dur:{med.get('duration','-')}  {med.get('with_food','')}",0,1)
        CY=pdf.get_y()+2; pdf.line(M+4,CY,W-M-4,CY); CY+=4

    notes=rx.get("notes")
    if notes and CY<230:
        pdf.set_xy(M,CY+2); pdf.set_text_color(NR,NG,NB); pdf.set_font("Arial","B",10)
        pdf.cell(CW,6,"Special Instructions:",0,1)
        pdf.set_xy(M+4,pdf.get_y()); pdf.set_text_color(BR,BG,BB)
        pdf.set_font("Arial","I",9); pdf.multi_cell(CW-4,5,_s(notes)[:300])

    FH=14; FY=H-FH; SigY=FY-18; SigX=W-M-62
    pdf.set_draw_color(NR,NG,NB); pdf.set_line_width(0.5)
    pdf.line(SigX,SigY,W-M,SigY); pdf.set_xy(SigX,SigY+2)
    pdf.set_text_color(NR,NG,NB); pdf.set_font("Arial","B",9)
    pdf.cell(62,5,"Doctor Signature & Seal",0,0,"C")
    pdf.set_fill_color(NR,NG,NB); pdf.rect(0,FY,W,FH,"F")
    pdf.set_xy(0,FY+3); pdf.set_text_color(WR,WG,WB); pdf.set_font("Arial","I",8)
    pdf.cell(W,6,f"Health is Wealth | 24/7 Emergency: 108 | {_s(hospital)} | Computer-generated",0,0,"C")

    return pdf.output(dest="S").encode("latin-1")


def _merge(template_bytes: bytes, overlay_bytes: bytes) -> bytes:
    tr = PdfReader(io.BytesIO(template_bytes))
    ov = PdfReader(io.BytesIO(overlay_bytes))
    w  = PdfWriter()
    for i in range(len(ov.pages)):
        p = tr.pages[min(i, len(tr.pages)-1)]
        p.merge_page(ov.pages[i])
        w.add_page(p)
    out = io.BytesIO(); w.write(out)
    return out.getvalue()


# ── Main generate route ───────────────────────────────────────────────────────

@router.get("/{prescription_id}/pdf", tags=["Prescriptions"])
def generate_prescription_pdf(prescription_id: str):
    """
    Generate a prescription PDF.

    If active template has LLM-detected coords → download template + stamp data values
    at detected positions → merge → return.
    Otherwise falls back to standalone styled PDF.
    """
    if FPDF is None:
        raise HTTPException(status_code=500, detail="fpdf not installed")

    sb = get_supabase()
    r = sb.table("prescriptions").select("*").eq("prescription_id", prescription_id).execute()
    if not r.data:
        raise HTTPException(status_code=404, detail=f"Prescription {prescription_id} not found")
    rx = r.data[0]

    # Enrich rx with patient demographics for PDF display
    try:
        from datetime import date as _date
        pr = sb.table("patients").select("full_name,dob,date_of_birth,gender") \
               .eq("patient_id", rx.get("patient_id", "")).limit(1).execute()
        if pr.data:
            pt = pr.data[0]
            dob_str = pt.get("dob") or pt.get("date_of_birth", "")
            age_str = ""
            if dob_str:
                try:
                    dob = _date.fromisoformat(str(dob_str)[:10])
                    today = _date.today()
                    age = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
                    age_str = f"{age}y"
                except Exception:
                    pass
            gender_str = (pt.get("gender") or "").strip().capitalize()
            rx["_age_sex"] = f"{age_str} / {gender_str}" if age_str else gender_str
            rx["_patient_name"] = pt.get("full_name") or rx.get("patient_id", "N/A")
        else:
            rx["_age_sex"] = ""
            rx["_patient_name"] = rx.get("patient_id", "N/A")
    except Exception as _e:
        logger.warning(f"[Prescriptions] Patient lookup for PDF failed: {_e}")
        rx["_age_sex"] = ""
        rx["_patient_name"] = rx.get("patient_id", "N/A")

    tpl = _get_active_template(sb)
    logger.info(f"[Prescriptions] PDF for {prescription_id} | template: {tpl['template_name']}")

    coords   = tpl.get("field_coords")
    file_url = tpl.get("file_url","")
    medicines = rx.get("medicines", []) or []

    # Path A: template with LLM coords
    if coords and file_url and _PYPDF_OK:
        template_bytes = _download_template(file_url)
        if template_bytes:
            try:
                med_slots    = coords.get("medicine_slots", [])
                n_slots      = len(med_slots)
                overflow     = medicines[n_slots:]   # medicines beyond template capacity

                overlay      = _build_coord_overlay(rx, coords)
                merged_bytes = _merge(template_bytes, overlay)

                # If there are overflow medicines, append continuation page(s)
                if overflow:
                    logger.info(
                        f"[Prescriptions] {len(overflow)} overflow medicines — "
                        f"appending continuation page(s)"
                    )
                    writer = PdfWriter()
                    # Add the merged template page
                    for page in PdfReader(io.BytesIO(merged_bytes)).pages:
                        writer.add_page(page)

                    # Chunk overflow into pages of ~7 each and append
                    chunk_size = 7
                    for chunk_idx, start in enumerate(range(0, len(overflow), chunk_size), 2):
                        chunk  = overflow[start:start + chunk_size]
                        cont   = _build_overflow_page(chunk, tpl, chunk_idx)
                        for page in PdfReader(io.BytesIO(cont)).pages:
                            writer.add_page(page)

                    out = io.BytesIO(); writer.write(out)
                    merged_bytes = out.getvalue()

                logger.info(f"[Prescriptions] Final PDF: {len(merged_bytes)} bytes, "
                            f"{len(medicines)} medicines ({len(overflow) if overflow else 0} overflow)")
                return Response(
                    content=merged_bytes, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="prescription_{prescription_id}.pdf"'},
                )
            except Exception as e:
                logger.warning(f"[Prescriptions] Coord merge failed ({e}), using fallback")

    # Path B: standalone styled PDF
    logger.info(f"[Prescriptions] Using styled fallback for {prescription_id}")
    pdf_bytes = _build_styled_fallback(rx, tpl)
    return Response(
        content=pdf_bytes, media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="prescription_{prescription_id}.pdf"'},
    )


@router.get("/", tags=["Prescriptions"])
def list_prescriptions(patient_id: str = None):
    sb = get_supabase()
    q = sb.table("prescriptions").select("*").order("created_at", desc=True).limit(20)
    if patient_id:
        q = q.eq("patient_id", patient_id)
    return {"prescriptions": q.execute().data or []}


# ── Template Management ───────────────────────────────────────────────────────

@router.get("/templates/list", tags=["Prescriptions"])
def list_templates():
    sb = get_supabase()
    return {"templates": sb.table("prescription_templates").select("*").order("created_at", desc=True).execute().data or []}


def _run_coord_detection(template_id: str, file_url: str, file_bytes: bytes, sb):
    """
    Background task: detect field coords via LLM and store in DB.
    Called once per template upload.
    """
    from app.services.template_analyzer import detect_field_coords
    api_key = os.getenv("LOW_REASONING_API_KEY","")
    if not api_key:
        logger.warning("[Prescriptions] No LOW_REASONING_API_KEY — skipping coord detection")
        return

    logger.info(f"[Prescriptions] Starting LLM coord detection for template {template_id}")
    coords = detect_field_coords(file_bytes, api_key)
    if coords:
        try:
            sb.table("prescription_templates").update({
                "field_coords": coords,
                "coords_detected_at": "now()",
                "coords_model": "gemini-2.0-flash-lite",
            }).eq("id", template_id).execute()
            logger.info(f"[Prescriptions] Stored coords for template {template_id}: "
                        f"{len(coords.get('fields',{}))} fields, "
                        f"{len(coords.get('medicine_slots',[]))} med slots")
        except Exception as e:
            logger.error(f"[Prescriptions] Failed to store coords: {e}")
    else:
        logger.warning(f"[Prescriptions] Coord detection returned None for template {template_id}")


@router.post("/templates/upload", tags=["Prescriptions"])
async def upload_template(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    name: str = Form(...),
    hospital_name: str = Form(""),
    description: str = Form(""),
    includes: str = Form(""),
):
    """
    Upload a PDF template. After upload, kicks off a background LLM analysis
    to detect field coordinates and store them in the DB.
    """
    import uuid
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files accepted.")

    sb = get_supabase()
    file_bytes = await file.read()
    storage_path = f"templates/{uuid.uuid4().hex[:8]}_{file.filename}"

    try:
        sb.storage.from_("prescription-templates").upload(
            storage_path, file_bytes, {"content-type": "application/pdf"}
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Upload failed: {e}")

    file_url = (
        f"https://kwwepxwosffeppjdkoaj.supabase.co/storage/v1/object/public"
        f"/prescription-templates/{storage_path}"
    )
    tpl_id  = f"tpl-{uuid.uuid4().hex[:8]}"
    resolved = (hospital_name or "").strip().upper() or (
        file.filename.replace(".pdf","").replace("_"," ").upper()
    )

    sb.table("prescription_templates").insert({
        "id": tpl_id, "name": name, "hospital_name": resolved,
        "description": description, "file_name": file.filename,
        "file_url": file_url, "file_size": f"{len(file_bytes)/1024/1024:.1f} MB",
        "pages": 1,
        "includes": [s.strip() for s in includes.split(",") if s.strip()],
        "is_active": False,
        "field_coords": None,     # will be populated by background task
    }).execute()

    # Kick off LLM coord detection in background (non-blocking)
    background_tasks.add_task(_run_coord_detection, tpl_id, file_url, file_bytes, sb)

    return {
        "status": "success",
        "template_id": tpl_id,
        "file_url": file_url,
        "message": "Template uploaded. Field coordinates are being detected by AI in the background (takes ~10s).",
    }


@router.post("/templates/{template_id}/reanalyze", tags=["Prescriptions"])
async def reanalyze_template(template_id: str, background_tasks: BackgroundTasks):
    """Re-trigger LLM field detection for an existing template (e.g. if first attempt failed)."""
    sb = get_supabase()
    r = sb.table("prescription_templates").select("file_url").eq("id", template_id).execute()
    if not r.data:
        raise HTTPException(status_code=404, detail="Template not found")
    file_url = r.data[0]["file_url"]
    template_bytes = _download_template(file_url)
    if not template_bytes:
        raise HTTPException(status_code=502, detail="Could not download template from storage")
    background_tasks.add_task(_run_coord_detection, template_id, file_url, template_bytes, sb)
    return {"status": "reanalysis_started", "template_id": template_id}


@router.post("/templates/{template_id}/activate", tags=["Prescriptions"])
def activate_template(template_id: str):
    sb = get_supabase()
    sb.table("prescription_templates").update({"is_active": False}).neq("id","").execute()
    sb.table("prescription_templates").update({"is_active": True}).eq("id", template_id).execute()
    return {"status": "success", "active_template": template_id}


@router.delete("/templates/{template_id}", tags=["Prescriptions"])
def delete_template(template_id: str):
    sb = get_supabase()
    sb.table("prescription_templates").delete().eq("id", template_id).execute()
    return {"status": "deleted", "template_id": template_id}
