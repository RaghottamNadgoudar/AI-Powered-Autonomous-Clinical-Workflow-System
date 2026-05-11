from fastapi import APIRouter, HTTPException, Depends
from fastapi.responses import Response
from app.services.supabase_client import get_supabase
import json
from io import BytesIO

try:
    from fpdf import FPDF
except ImportError:
    FPDF = None

router = APIRouter()

@router.get("/{prescription_id}/pdf", tags=["prescriptions"])
def generate_prescription_pdf(prescription_id: str):
    if FPDF is None:
        raise HTTPException(status_code=500, detail="fpdf library is not installed on the server.")

    sb = get_supabase()
    result = sb.table("prescriptions").select("*").eq("prescription_id", prescription_id).execute()
    
    if not result.data:
        raise HTTPException(status_code=404, detail="Prescription not found")
        
    rx = result.data[0]
    
    # Generate PDF
    pdf = FPDF()
    pdf.add_page()
    
    # Header
    pdf.set_font('Arial', 'B', 24)
    pdf.cell(190, 20, 'ST. JUDE GENERAL HOSPITAL', 0, 1, 'C')
    pdf.set_font('Arial', '', 12)
    pdf.cell(190, 10, '123 Medical Plaza, Health City | Phone: (555) 123-4567', 0, 1, 'C')
    pdf.line(10, 40, 200, 40)
    
    pdf.ln(15)
    pdf.set_font('Arial', 'B', 14)
    pdf.cell(190, 10, 'PRESCRIPTION', 0, 1, 'C')
    
    pdf.ln(10)
    pdf.set_font('Arial', '', 12)
    pdf.cell(95, 10, f"Patient ID: {rx.get('patient_id', 'N/A')}", 0, 0)
    pdf.cell(95, 10, f"Date: {rx.get('created_at', 'N/A')[:10]}", 0, 1)
    pdf.cell(95, 10, f"Prescription ID: {rx.get('prescription_id', 'N/A')}", 0, 0)
    pdf.cell(95, 10, f"Encounter ID: {rx.get('encounter_id', 'N/A') or 'N/A'}", 0, 1)
    
    pdf.ln(15)
    pdf.set_font('Arial', 'B', 24)
    pdf.cell(20, 10, 'Rx', 0, 1)
    
    pdf.set_font('Arial', '', 12)
    pdf.ln(5)
    
    medicines = rx.get('medicines', [])
    for i, med in enumerate(medicines, 1):
        name = med.get('name', 'Unknown')
        dosage = med.get('dosage', '')
        cycle = med.get('cycle', '')
        duration = med.get('duration', '')
        food = med.get('with_food', '')
        
        pdf.set_font('Arial', 'B', 12)
        pdf.cell(190, 10, f"{i}. {name}", 0, 1)
        pdf.set_font('Arial', '', 11)
        pdf.cell(190, 8, f"    Dosage: {dosage} | Cycle: {cycle}", 0, 1)
        pdf.cell(190, 8, f"    Duration: {duration} | Instructions: {food}", 0, 1)
        pdf.ln(2)
        
    pdf.ln(10)
    notes = rx.get('notes')
    if notes:
        pdf.set_font('Arial', 'B', 12)
        pdf.cell(190, 10, "Special Instructions / Notes:", 0, 1)
        pdf.set_font('Arial', '', 11)
        pdf.multi_cell(190, 8, notes)
        
    pdf.ln(30)
    pdf.set_font('Arial', '', 12)
    pdf.cell(120, 10, '', 0, 0)
    pdf.cell(70, 10, '________________________', 0, 1, 'C')
    pdf.cell(120, 10, '', 0, 0)
    pdf.cell(70, 10, f"Doctor ID: {rx.get('doctor_id', 'Signature')}", 0, 1, 'C')
    
    # Output PDF to response
    pdf_bytes = pdf.output(dest='S').encode('latin-1')
    
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f"inline; filename=prescription_{prescription_id}.pdf"
        }
    )
