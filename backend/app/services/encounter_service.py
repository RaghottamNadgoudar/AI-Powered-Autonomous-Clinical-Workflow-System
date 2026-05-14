"""
EncounterService — Clinical Visit Lifecycle Management.

Adapted from OpenEMR's EncounterService.php and form_encounter table patterns.

Key differences from OpenEMR:
  - Uses human-readable IDs (ENC-YYYYMMDD-XXXX) instead of binary UUIDs
  - Event side effects are explicit method calls (not PHP event dispatcher)
  - All DB ops go through Supabase client (no raw sqlStatement calls)
  - Designed for agentic triggers, not form submission

Flow:
  Admission confirmed → auto-create encounter (open)
  Encounter open → clinical notes, diagnoses, procedure codes added
  Encounter closed → triggers draft invoice generation
"""

import uuid
import logging
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)


def _generate_encounter_id() -> str:
    """Generate human-readable encounter ID: ENC-YYYYMMDD-XXXX"""
    date_str = datetime.now().strftime("%Y%m%d")
    suffix = uuid.uuid4().hex[:4].upper()
    return f"ENC-{date_str}-{suffix}"


class EncounterService:
    """
    Service layer for encounter (clinical visit) management.

    All agents should use this service — never query encounter tables directly.
    Mirrors OpenEMR's EncounterService pattern: validate → persist → event side-effect.
    """

    def __init__(self):
        from app.services.supabase_client import get_supabase
        self._sb = get_supabase()

    # ── Create ──────────────────────────────────────────────────────────────

    def create_encounter(
        self,
        patient_id: str,
        created_by: str,
        encounter_type: str = "outpatient",
        facility_department: str = "general",
        chief_complaint: str = "",
        provider_id: Optional[str] = None,
        provider_name: Optional[str] = None,
        admission_id: Optional[str] = None,
        diagnosis_codes: Optional[list] = None,
        notes: Optional[str] = None,
    ) -> dict:
        """
        Create a new clinical encounter (visit).

        Called by:
          - AdmissionAgent: auto-creates inpatient encounter on bed confirmation
          - EncounterAgent: conversational wizard for standalone encounters

        Returns encounter dict or raises on failure.
        """
        encounter_id = _generate_encounter_id()
        now = datetime.now(timezone.utc).isoformat()

        # Resolve provider name from users table if not provided
        if provider_id and not provider_name:
            provider_name = self._resolve_provider_name(provider_id)

        payload = {
            "encounter_id":        encounter_id,
            "patient_id":          patient_id,
            "admission_id":        admission_id,
            "encounter_type":      encounter_type,
            "encounter_date":      now,
            "provider_id":         provider_id,
            "provider_name":       provider_name or "",
            "facility_department": facility_department,
            "chief_complaint":     chief_complaint,
            "diagnosis_codes":     diagnosis_codes or [],
            "status":              "open",
            "notes":               notes or "",
            "created_by":          created_by,
            "created_at":          now,
        }

        result = self._sb.table("encounters").insert(payload).execute()
        if not result.data:
            raise RuntimeError(f"Failed to create encounter for patient {patient_id}")

        logger.info("[EncounterService] Created encounter %s for patient %s", encounter_id, patient_id)
        return result.data[0]

    # ── Read ─────────────────────────────────────────────────────────────────

    def get_encounter(self, encounter_id: str) -> Optional[dict]:
        """Fetch a single encounter by ID."""
        res = self._sb.table("encounters").select("*").eq("encounter_id", encounter_id).execute()
        return res.data[0] if res.data else None

    def get_patient_encounters(self, patient_id: str, status: Optional[str] = None) -> list:
        """
        Get all encounters for a patient, newest first.
        Mirrors OpenEMR's getEncountersForPatient() pattern.
        """
        q = self._sb.table("encounters").select("*").eq("patient_id", patient_id)
        if status:
            q = q.eq("status", status)
        res = q.order("encounter_date", desc=True).execute()
        return res.data or []

    def get_open_encounter_for_admission(self, admission_id: str) -> Optional[dict]:
        """Find the open encounter linked to an admission."""
        res = (
            self._sb.table("encounters")
            .select("*")
            .eq("admission_id", admission_id)
            .eq("status", "open")
            .limit(1)
            .execute()
        )
        return res.data[0] if res.data else None

    # ── Update ────────────────────────────────────────────────────────────────

    def add_diagnosis(self, encounter_id: str, icd10_codes: list[str]) -> dict:
        """
        Append ICD-10 diagnosis codes to an encounter.
        Merges with existing codes (no duplicates).
        """
        enc = self.get_encounter(encounter_id)
        if not enc:
            raise ValueError(f"Encounter {encounter_id} not found")
        if enc["status"] == "closed":
            raise ValueError(f"Encounter {encounter_id} is already closed")

        existing = enc.get("diagnosis_codes") or []
        merged = list(set(existing + icd10_codes))

        res = (
            self._sb.table("encounters")
            .update({"diagnosis_codes": merged})
            .eq("encounter_id", encounter_id)
            .execute()
        )
        logger.info("[EncounterService] Added diagnoses %s to %s", icd10_codes, encounter_id)
        return res.data[0] if res.data else enc

    def update_provider(self, encounter_id: str, provider_id: str) -> dict:
        """Assign or change the attending provider for an encounter."""
        provider_name = self._resolve_provider_name(provider_id)
        res = (
            self._sb.table("encounters")
            .update({"provider_id": provider_id, "provider_name": provider_name})
            .eq("encounter_id", encounter_id)
            .execute()
        )
        return res.data[0] if res.data else {}

    def close_encounter(self, encounter_id: str, diagnosis_codes: Optional[list] = None, notes: Optional[str] = None) -> dict:
        """
        Finalize a clinical encounter.

        Side effect: triggers BillingService.generate_invoice() if any
        encounter_billing line items exist.

        Mirrors OpenEMR's FeeSheet::closeVisit() pattern.
        """
        enc = self.get_encounter(encounter_id)
        if not enc:
            raise ValueError(f"Encounter {encounter_id} not found")
        if enc["status"] == "closed":
            raise ValueError(f"Encounter {encounter_id} is already closed")

        now = datetime.now(timezone.utc).isoformat()
        update_payload: dict = {"status": "closed", "closed_at": now}
        if diagnosis_codes:
            existing = enc.get("diagnosis_codes") or []
            update_payload["diagnosis_codes"] = list(set(existing + diagnosis_codes))
        if notes:
            update_payload["notes"] = notes

        res = (
            self._sb.table("encounters")
            .update(update_payload)
            .eq("encounter_id", encounter_id)
            .execute()
        )
        closed_enc = res.data[0] if res.data else enc
        logger.info("[EncounterService] Closed encounter %s", encounter_id)

        # ── Event side effect: auto-generate draft invoice ────────────────
        try:
            from app.services.billing_service import BillingService
            bs = BillingService()
            line_items = bs.get_line_items(encounter_id)
            if line_items:
                invoice = bs.generate_invoice(encounter_id, created_by="system")
                logger.info(
                    "[EncounterService] Auto-generated invoice %s for encounter %s",
                    invoice.get("invoice_id"), encounter_id
                )
        except Exception as e:
            logger.warning("[EncounterService] Invoice auto-generation failed (non-fatal): %s", e)

        return closed_enc

    # ── Helpers ──────────────────────────────────────────────────────────────

    def _resolve_provider_name(self, provider_id: str) -> str:
        """Look up provider full name from users table."""
        try:
            res = self._sb.table("users").select("full_name").eq("id", provider_id).limit(1).execute()
            if res.data:
                return res.data[0].get("full_name", "")
        except Exception:
            pass
        return ""

    def get_summary(self, encounter_id: str) -> dict:
        """
        Return a human-readable summary of an encounter including billing totals.
        Mirrors OpenEMR's InvoiceSummary pattern.
        """
        enc = self.get_encounter(encounter_id)
        if not enc:
            return {"error": f"Encounter {encounter_id} not found"}

        # Get billing line items
        try:
            line_res = (
                self._sb.table("encounter_billing")
                .select("fee, units, status, code_type, code, code_text")
                .eq("encounter_id", encounter_id)
                .execute()
            )
            lines = line_res.data or []
        except Exception:
            lines = []

        total_charge = sum(float(l.get("fee", 0)) * int(l.get("units", 1)) for l in lines)
        paid_lines = [l for l in lines if l.get("status") == "paid"]
        total_paid = sum(float(l.get("fee", 0)) * int(l.get("units", 1)) for l in paid_lines)

        return {
            "encounter_id":        encounter_id,
            "patient_id":          enc["patient_id"],
            "status":              enc["status"],
            "encounter_date":      enc["encounter_date"],
            "department":          enc["facility_department"],
            "provider":            enc.get("provider_name", ""),
            "chief_complaint":     enc["chief_complaint"],
            "diagnosis_codes":     enc.get("diagnosis_codes", []),
            "line_item_count":     len(lines),
            "total_charge":        round(total_charge, 2),
            "total_paid":          round(total_paid, 2),
            "balance":             round(total_charge - total_paid, 2),
        }


# Singleton
encounter_service = EncounterService()
