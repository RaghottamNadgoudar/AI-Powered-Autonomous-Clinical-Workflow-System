"""
Billing Forms API — PDF download endpoints for billing documents.

Routes:
  GET /api/billing/forms/statement/{patient_id}/pdf
  GET /api/billing/forms/eob/{claim_id}/pdf
  GET /api/billing/forms/cms1500/{claim_id}/pdf
  GET /api/billing/forms/ub04/{claim_id}/pdf
"""

import logging
from fastapi import APIRouter, HTTPException
from fastapi.responses import Response

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/billing/forms", tags=["billing-forms"])


@router.get("/statement/{patient_id}/pdf")
async def download_patient_statement(patient_id: str):
    """Generate and download a patient billing statement PDF."""
    try:
        from app.services.billing_pdf_service import BillingPdfService
        pdf_bytes = BillingPdfService().generate_patient_statement(patient_id)
        return Response(
            content=bytes(pdf_bytes),
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=statement_{patient_id}.pdf"},
        )
    except Exception as e:
        logger.error(f"[BillingForms] Statement generation failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/bill/{patient_id}/pdf")
async def download_patient_bill(patient_id: str):
    """
    Generate and download a comprehensive patient bill PDF.
    Includes patient info, insurance breakdown, claim summary,
    payment history, and total amount due.
    """
    try:
        from app.services.billing_pdf_service import BillingPdfService
        pdf_bytes = BillingPdfService().generate_patient_bill(patient_id)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="bill_{patient_id}.pdf"',
            },
        )
    except Exception as e:
        logger.error(f"[BillingForms] Patient bill generation failed for {patient_id}: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/eob/{claim_id}/pdf")
async def download_eob(claim_id: str):
    """Generate and download an Explanation of Benefits PDF."""
    try:
        from app.services.billing_pdf_service import BillingPdfService
        pdf_bytes = BillingPdfService().generate_eob_pdf(claim_id)
        return Response(
            content=bytes(pdf_bytes),
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=eob_{claim_id}.pdf"},
        )
    except Exception as e:
        logger.error(f"[BillingForms] EOB generation failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/cms1500/{claim_id}/pdf")
async def download_cms1500(claim_id: str):
    """Generate and download a CMS-1500 Professional Claim Form PDF."""
    try:
        from app.services.billing_pdf_service import BillingPdfService
        pdf_bytes = BillingPdfService().generate_cms1500(claim_id)
        return Response(
            content=bytes(pdf_bytes),
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=cms1500_{claim_id}.pdf"},
        )
    except Exception as e:
        logger.error(f"[BillingForms] CMS-1500 generation failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/ub04/{claim_id}/pdf")
async def download_ub04(claim_id: str):
    """Generate and download a UB-04 Institutional Claim Form PDF."""
    try:
        from app.services.billing_pdf_service import BillingPdfService
        pdf_bytes = BillingPdfService().generate_ub04(claim_id)
        return Response(
            content=bytes(pdf_bytes),
            media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename=ub04_{claim_id}.pdf"},
        )
    except Exception as e:
        logger.error(f"[BillingForms] UB-04 generation failed: {e}")
        raise HTTPException(status_code=500, detail=str(e))


# ── Data endpoints for frontend dashboard ────────────────────────────────

@router.get("/data/invoices")
async def get_invoices():
    """Return all invoices for the billing dashboard."""
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        res = sb.table("billing").select("*").order("created_at", desc=True).limit(100).execute()
        return res.data or []
    except Exception as e:
        logger.error(f"[BillingForms] Invoice fetch failed: {e}")
        return []


@router.get("/data/claims")
async def get_claims():
    """Return all claims for the billing dashboard."""
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        res = sb.table("claims").select("*").order("created_at", desc=True).limit(100).execute()
        return res.data or []
    except Exception as e:
        logger.error(f"[BillingForms] Claims fetch failed: {e}")
        return []


@router.get("/data/prior_auths")
async def get_prior_auths():
    """Return all prior authorizations for the billing dashboard."""
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        res = sb.table("prior_authorizations").select("*").order("created_at", desc=True).limit(100).execute()
        return res.data or []
    except Exception as e:
        logger.error(f"[BillingForms] PA fetch failed: {e}")
        return []


@router.get("/data/denials")
async def get_denials():
    """Return all claim denials for the billing dashboard."""
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        res = sb.table("claim_denials").select("*").order("created_at", desc=True).limit(100).execute()
        return res.data or []
    except Exception as e:
        logger.error(f"[BillingForms] Denials fetch failed: {e}")
        return []
