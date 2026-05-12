"""
Billing PDF Service — Generate UB-04, CMS-1500, Patient Statement, and EOB PDFs.

Uses fpdf (already installed) with the same sanitization approach as prescriptions.
All forms are generated dynamically from live database data.
"""

import io
import logging
from datetime import datetime
from typing import Optional

from fpdf import FPDF

logger = logging.getLogger(__name__)


def _sanitize(text) -> str:
    """Sanitize text for fpdf latin-1 encoding."""
    if text is None:
        return ""
    return str(text).encode("latin-1", errors="replace").decode("latin-1")


def _safe_float(val, default=0.0) -> float:
    try:
        return float(val) if val else default
    except (ValueError, TypeError):
        return default


class BillingPdfService:
    """Generate billing-related PDF documents."""

    # ── Patient Invoice / Statement ──────────────────────────────────────────

    def generate_patient_statement(self, patient_id: str) -> bytes:
        """Generate an itemized patient billing statement PDF."""
        from app.services.billing_service import BillingService
        from app.services.supabase_client import get_supabase
        svc = BillingService()
        sb = get_supabase()

        # Get patient info
        pat_res = sb.table("patients").select("*").eq("patient_id", patient_id).execute()
        patient = pat_res.data[0] if pat_res.data else {}

        # Get all invoices
        inv_res = sb.table("billing").select("*").eq("patient_id", patient_id).order("created_at", desc=True).execute()
        invoices = inv_res.data or []

        pdf = FPDF()
        pdf.add_page()
        pdf.set_auto_page_break(auto=True, margin=15)

        # Header
        pdf.set_fill_color(20, 60, 120)
        pdf.rect(0, 0, 210, 35, "F")
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Helvetica", "B", 18)
        pdf.cell(0, 15, _sanitize("PATIENT BILLING STATEMENT"), ln=True, align="C")
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(0, 8, _sanitize(f"Generated: {datetime.now().strftime('%B %d, %Y')}"), ln=True, align="C")
        pdf.ln(10)

        # Patient Info
        pdf.set_text_color(0, 0, 0)
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, "Patient Information", ln=True)
        pdf.set_draw_color(20, 60, 120)
        pdf.line(10, pdf.get_y(), 200, pdf.get_y())
        pdf.ln(3)
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(50, 6, "Patient ID:", 0)
        pdf.cell(0, 6, _sanitize(patient_id), 0, ln=True)
        pdf.cell(50, 6, "Name:", 0)
        pdf.cell(0, 6, _sanitize(patient.get("full_name", "N/A")), 0, ln=True)
        pdf.cell(50, 6, "DOB:", 0)
        pdf.cell(0, 6, _sanitize(patient.get("dob", "N/A")), 0, ln=True)
        pdf.ln(6)

        # Invoice Table
        pdf.set_font("Helvetica", "B", 12)
        pdf.cell(0, 8, "Invoice Summary", ln=True)
        pdf.line(10, pdf.get_y(), 200, pdf.get_y())
        pdf.ln(3)

        # Table header
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_fill_color(240, 240, 245)
        pdf.cell(40, 7, "Invoice ID", 1, 0, "C", True)
        pdf.cell(30, 7, "Date", 1, 0, "C", True)
        pdf.cell(35, 7, "Amount", 1, 0, "C", True)
        pdf.cell(35, 7, "Insurance", 1, 0, "C", True)
        pdf.cell(30, 7, "Status", 1, 0, "C", True)
        pdf.ln()

        pdf.set_font("Helvetica", "", 9)
        total_due = 0
        for inv in invoices:
            amt = _safe_float(inv.get("total_amount"))
            total_due += amt if inv.get("status") == "pending" else 0
            pdf.cell(40, 6, _sanitize(inv.get("invoice_id", "")), 1, 0, "C")
            pdf.cell(30, 6, _sanitize(str(inv.get("created_at", ""))[:10]), 1, 0, "C")
            pdf.cell(35, 6, f"${amt:,.2f}", 1, 0, "R")
            pdf.cell(35, 6, _sanitize(inv.get("insurance_provider", "Self-pay") or "Self-pay"), 1, 0, "C")
            pdf.cell(30, 6, _sanitize(inv.get("status", "").upper()), 1, 0, "C")
            pdf.ln()

        # Total
        pdf.ln(4)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(105, 8, "")
        pdf.cell(35, 8, "TOTAL DUE:", 0, 0, "R")
        pdf.cell(30, 8, f"${total_due:,.2f}", 0, 0, "R")
        pdf.ln(15)

        # Footer
        pdf.set_font("Helvetica", "I", 8)
        pdf.set_text_color(128, 128, 128)
        pdf.cell(0, 5, "This is a computer-generated statement. Please contact billing for questions.", 0, ln=True, align="C")

        return pdf.output()

    # ── EOB / Remittance Advice ──────────────────────────────────────────────

    def generate_eob_pdf(self, claim_id: str) -> bytes:
        """Generate Explanation of Benefits PDF for a claim."""
        from app.services.billing_service import BillingService
        eob_data = BillingService().generate_eob_data(claim_id)
        claim = eob_data["claim"]
        patient = eob_data.get("patient", {})
        policy = eob_data.get("policy", {})
        lines = eob_data.get("line_items", [])
        transactions = eob_data.get("transactions", [])

        pdf = FPDF()
        pdf.add_page()
        pdf.set_auto_page_break(auto=True, margin=15)

        # Header
        pdf.set_fill_color(0, 100, 80)
        pdf.rect(0, 0, 210, 35, "F")
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Helvetica", "B", 16)
        pdf.cell(0, 15, "EXPLANATION OF BENEFITS", ln=True, align="C")
        pdf.set_font("Helvetica", "", 10)
        pdf.cell(0, 8, _sanitize(f"Claim: {claim_id}"), ln=True, align="C")
        pdf.ln(10)

        # Claim Summary
        pdf.set_text_color(0, 0, 0)
        pdf.set_font("Helvetica", "B", 11)
        pdf.cell(0, 7, "Claim Summary", ln=True)
        pdf.set_draw_color(0, 100, 80)
        pdf.line(10, pdf.get_y(), 200, pdf.get_y())
        pdf.ln(3)
        pdf.set_font("Helvetica", "", 9)

        info = [
            ("Patient", _sanitize(patient.get("full_name", "N/A"))),
            ("Patient ID", _sanitize(claim.get("patient_id", ""))),
            ("Encounter", _sanitize(claim.get("encounter_id", ""))),
            ("Status", claim.get("status", "").upper()),
            ("Total Charge", f"${_safe_float(claim.get('total_charge')):,.2f}"),
            ("Insurance Paid", f"${_safe_float(claim.get('total_paid')):,.2f}"),
            ("Adjustments", f"${_safe_float(claim.get('total_adjusted')):,.2f}"),
            ("Insurer", _sanitize(policy.get("provider_name", "N/A"))),
            ("Policy #", _sanitize(policy.get("policy_number", "N/A"))),
        ]
        for label, val in info:
            pdf.cell(45, 6, f"{label}:", 0)
            pdf.cell(0, 6, val, 0, ln=True)
        pdf.ln(5)

        # Line Items
        if lines:
            pdf.set_font("Helvetica", "B", 11)
            pdf.cell(0, 7, "Service Details", ln=True)
            pdf.line(10, pdf.get_y(), 200, pdf.get_y())
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 8)
            pdf.set_fill_color(240, 240, 245)
            pdf.cell(25, 6, "Code", 1, 0, "C", True)
            pdf.cell(60, 6, "Description", 1, 0, "C", True)
            pdf.cell(20, 6, "Units", 1, 0, "C", True)
            pdf.cell(25, 6, "Fee", 1, 0, "C", True)
            pdf.cell(25, 6, "Total", 1, 0, "C", True)
            pdf.cell(25, 6, "Status", 1, 0, "C", True)
            pdf.ln()
            pdf.set_font("Helvetica", "", 8)
            for item in lines:
                fee = _safe_float(item.get("fee"))
                units = int(item.get("units", 1) or 1)
                pdf.cell(25, 5, _sanitize(item.get("code", "")), 1, 0, "C")
                pdf.cell(60, 5, _sanitize(item.get("code_text", "")[:35]), 1, 0, "L")
                pdf.cell(20, 5, str(units), 1, 0, "C")
                pdf.cell(25, 5, f"${fee:,.2f}", 1, 0, "R")
                pdf.cell(25, 5, f"${fee * units:,.2f}", 1, 0, "R")
                pdf.cell(25, 5, _sanitize(item.get("status", "").upper()), 1, 0, "C")
                pdf.ln()
        pdf.ln(5)

        # Payment Transactions
        if transactions:
            pdf.set_font("Helvetica", "B", 11)
            pdf.cell(0, 7, "Payment Transactions", ln=True)
            pdf.line(10, pdf.get_y(), 200, pdf.get_y())
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 8)
            pdf.set_fill_color(240, 240, 245)
            pdf.cell(30, 6, "Date", 1, 0, "C", True)
            pdf.cell(30, 6, "Type", 1, 0, "C", True)
            pdf.cell(30, 6, "Payer", 1, 0, "C", True)
            pdf.cell(30, 6, "Amount", 1, 0, "C", True)
            pdf.ln()
            pdf.set_font("Helvetica", "", 8)
            for txn in transactions:
                pdf.cell(30, 5, _sanitize(str(txn.get("posted_at", ""))[:10]), 1, 0, "C")
                pdf.cell(30, 5, _sanitize(txn.get("transaction_type", "")), 1, 0, "C")
                pdf.cell(30, 5, _sanitize(txn.get("payer_type", "")), 1, 0, "C")
                pdf.cell(30, 5, f"${_safe_float(txn.get('amount')):,.2f}", 1, 0, "R")
                pdf.ln()

        # Footer
        pdf.ln(10)
        pdf.set_font("Helvetica", "I", 8)
        pdf.set_text_color(128, 128, 128)
        pdf.cell(0, 5, "This is not a bill. It is an explanation of how your benefits were applied.", 0, ln=True, align="C")

        return pdf.output()

    # ── CMS-1500 Professional Claim ──────────────────────────────────────────

    def generate_cms1500(self, claim_id: str) -> bytes:
        """Generate a CMS-1500-style professional claim form PDF."""
        from app.services.billing_service import BillingService
        eob = BillingService().generate_eob_data(claim_id)
        claim = eob["claim"]
        patient = eob.get("patient", {})
        policy = eob.get("policy", {})
        lines = eob.get("line_items", [])

        pdf = FPDF()
        pdf.add_page()
        pdf.set_auto_page_break(auto=True, margin=15)

        # Title
        pdf.set_fill_color(180, 30, 30)
        pdf.rect(0, 0, 210, 30, "F")
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Helvetica", "B", 16)
        pdf.cell(0, 12, "HEALTH INSURANCE CLAIM FORM", ln=True, align="C")
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(0, 7, "CMS-1500 (02/12) — PROFESSIONAL CLAIM", ln=True, align="C")
        pdf.ln(8)

        pdf.set_text_color(0, 0, 0)
        pdf.set_font("Helvetica", "B", 10)

        # Box 1: Insurance Info
        self._box(pdf, "1. INSURANCE INFORMATION", [
            f"Insurer: {_sanitize(policy.get('provider_name', 'N/A'))}",
            f"Policy #: {_sanitize(policy.get('policy_number', 'N/A'))}",
            f"Group #: {_sanitize(policy.get('group_number', 'N/A'))}",
        ])

        # Box 2: Patient Info
        self._box(pdf, "2. PATIENT INFORMATION", [
            f"Name: {_sanitize(patient.get('full_name', 'N/A'))}",
            f"DOB: {_sanitize(patient.get('dob', 'N/A'))}",
            f"Gender: {_sanitize(patient.get('gender', 'N/A'))}",
            f"Patient ID: {_sanitize(claim.get('patient_id', ''))}",
        ])

        # Box 21: Diagnosis Codes
        icd_codes = claim.get("icd10_codes") or []
        self._box(pdf, "21. DIAGNOSIS CODES (ICD-10)", [
            f"  {chr(65 + i)}. {code}" for i, code in enumerate(icd_codes[:8])
        ] or ["  No ICD-10 codes recorded"])

        # Box 24: Service Lines
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(0, 7, "24. SERVICE LINES", ln=True)
        pdf.set_font("Helvetica", "B", 7)
        pdf.set_fill_color(245, 245, 250)
        pdf.cell(22, 5, "Date", 1, 0, "C", True)
        pdf.cell(20, 5, "CPT", 1, 0, "C", True)
        pdf.cell(55, 5, "Description", 1, 0, "C", True)
        pdf.cell(15, 5, "Diag", 1, 0, "C", True)
        pdf.cell(20, 5, "Fee", 1, 0, "C", True)
        pdf.cell(12, 5, "Units", 1, 0, "C", True)
        pdf.cell(22, 5, "Total", 1, 0, "C", True)
        pdf.ln()
        pdf.set_font("Helvetica", "", 7)
        dos = str(claim.get("date_of_service") or claim.get("created_at", ""))[:10]
        for item in lines:
            fee = _safe_float(item.get("fee"))
            units = int(item.get("units", 1) or 1)
            pdf.cell(22, 5, dos, 1, 0, "C")
            pdf.cell(20, 5, _sanitize(item.get("code", "")), 1, 0, "C")
            pdf.cell(55, 5, _sanitize(item.get("code_text", "")[:30]), 1, 0, "L")
            pdf.cell(15, 5, "A", 1, 0, "C")
            pdf.cell(20, 5, f"${fee:,.2f}", 1, 0, "R")
            pdf.cell(12, 5, str(units), 1, 0, "C")
            pdf.cell(22, 5, f"${fee * units:,.2f}", 1, 0, "R")
            pdf.ln()

        # Totals
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 10)
        pdf.cell(132, 7, "")
        pdf.cell(22, 7, "TOTAL:", 0, 0, "R")
        pdf.cell(22, 7, f"${_safe_float(claim.get('total_charge')):,.2f}", 0, ln=True, align="R")

        # Box 31: Signature
        pdf.ln(8)
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(0, 6, "31. SIGNATURE OF PHYSICIAN: ________________________________", ln=True)
        pdf.cell(0, 6, f"    Date: {datetime.now().strftime('%m/%d/%Y')}", ln=True)

        # Box 33: Provider
        pdf.ln(3)
        pdf.cell(0, 6, f"33. PROVIDER NPI: {_sanitize(claim.get('provider_npi', 'N/A'))}", ln=True)
        pdf.cell(0, 6, f"    Auth #: {_sanitize(claim.get('auth_number', 'N/A'))}", ln=True)

        return pdf.output()

    # ── UB-04 Institutional Claim ────────────────────────────────────────────

    def generate_ub04(self, claim_id: str) -> bytes:
        """Generate a UB-04-style institutional claim form PDF."""
        from app.services.billing_service import BillingService
        eob = BillingService().generate_eob_data(claim_id)
        claim = eob["claim"]
        patient = eob.get("patient", {})
        policy = eob.get("policy", {})
        lines = eob.get("line_items", [])

        pdf = FPDF()
        pdf.add_page("L")  # Landscape for UB-04
        pdf.set_auto_page_break(auto=True, margin=15)

        # Title bar
        pdf.set_fill_color(10, 50, 100)
        pdf.rect(0, 0, 297, 25, "F")
        pdf.set_text_color(255, 255, 255)
        pdf.set_font("Helvetica", "B", 14)
        pdf.cell(0, 12, "UB-04 UNIFORM BILLING FORM — INSTITUTIONAL CLAIM", ln=True, align="C")
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(0, 6, _sanitize(f"Claim: {claim_id} | Date: {datetime.now().strftime('%m/%d/%Y')}"), ln=True, align="C")
        pdf.ln(8)

        pdf.set_text_color(0, 0, 0)
        # Patient + Insurance grid
        pdf.set_font("Helvetica", "B", 9)
        col_w = 90
        y_start = pdf.get_y()
        pdf.cell(col_w, 6, "PATIENT INFORMATION", 0, ln=True)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(col_w, 5, f"Name: {_sanitize(patient.get('full_name', 'N/A'))}", 0, ln=True)
        pdf.cell(col_w, 5, f"DOB: {_sanitize(patient.get('dob', 'N/A'))} | Gender: {_sanitize(patient.get('gender', 'N/A'))}", 0, ln=True)
        pdf.cell(col_w, 5, f"Patient ID: {_sanitize(claim.get('patient_id', ''))}", 0, ln=True)

        pdf.set_xy(col_w + 20, y_start)
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(col_w, 6, "PAYER INFORMATION", 0, ln=True)
        pdf.set_x(col_w + 20)
        pdf.set_font("Helvetica", "", 8)
        pdf.cell(col_w, 5, f"Insurer: {_sanitize(policy.get('provider_name', 'Self-pay'))}", 0, ln=True)
        pdf.set_x(col_w + 20)
        pdf.cell(col_w, 5, f"Policy #: {_sanitize(policy.get('policy_number', 'N/A'))}", 0, ln=True)
        pdf.set_x(col_w + 20)
        pdf.cell(col_w, 5, f"Auth #: {_sanitize(claim.get('auth_number', 'N/A'))}", 0, ln=True)
        pdf.ln(5)

        # Revenue codes / service lines
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(0, 7, "REVENUE CODES / SERVICE LINES", ln=True)
        pdf.set_font("Helvetica", "B", 7)
        pdf.set_fill_color(230, 235, 245)
        headers = [("Rev", 15), ("CPT/HCPCS", 25), ("Description", 70), ("Date", 22),
                   ("Units", 15), ("Rate", 25), ("Total", 25), ("Status", 20)]
        for h, w in headers:
            pdf.cell(w, 5, h, 1, 0, "C", True)
        pdf.ln()

        pdf.set_font("Helvetica", "", 7)
        dos = str(claim.get("date_of_service") or claim.get("created_at", ""))[:10]
        for item in lines:
            fee = _safe_float(item.get("fee"))
            units = int(item.get("units", 1) or 1)
            pdf.cell(15, 5, "0250", 1, 0, "C")
            pdf.cell(25, 5, _sanitize(item.get("code", "")), 1, 0, "C")
            pdf.cell(70, 5, _sanitize(item.get("code_text", "")[:40]), 1, 0, "L")
            pdf.cell(22, 5, dos, 1, 0, "C")
            pdf.cell(15, 5, str(units), 1, 0, "C")
            pdf.cell(25, 5, f"${fee:,.2f}", 1, 0, "R")
            pdf.cell(25, 5, f"${fee * units:,.2f}", 1, 0, "R")
            pdf.cell(20, 5, _sanitize(item.get("status", "").upper()), 1, 0, "C")
            pdf.ln()

        # Totals bar
        pdf.ln(3)
        pdf.set_font("Helvetica", "B", 10)
        total = _safe_float(claim.get("total_charge"))
        pdf.cell(172, 7, "")
        pdf.cell(25, 7, "TOTAL:", 0, 0, "R")
        pdf.cell(25, 7, f"${total:,.2f}", 0, ln=True, align="R")

        # ICD-10 codes
        icd_codes = claim.get("icd10_codes") or []
        if icd_codes:
            pdf.ln(3)
            pdf.set_font("Helvetica", "B", 9)
            pdf.cell(0, 6, "PRINCIPAL / OTHER DIAGNOSIS CODES (ICD-10)", ln=True)
            pdf.set_font("Helvetica", "", 8)
            codes_str = " | ".join(f"{chr(65+i)}. {c}" for i, c in enumerate(icd_codes[:8]))
            pdf.cell(0, 5, codes_str, ln=True)

        return pdf.output()

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _box(self, pdf: FPDF, title: str, lines: list[str]):
        """Draw a labeled box section on the PDF."""
        pdf.set_font("Helvetica", "B", 9)
        pdf.cell(0, 7, title, ln=True)
        pdf.set_font("Helvetica", "", 8)
        for line in lines:
            pdf.cell(0, 5, _sanitize(line), ln=True)
        pdf.ln(3)


# Singleton
billing_pdf_service = BillingPdfService()
