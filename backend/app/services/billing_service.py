"""
BillingService — Charge Entry, Invoice Generation, Claims, and Payments.

Adapted from OpenEMR's FeeSheet, BillingUtilities, InvoiceSummary, and Claim patterns.

Lifecycle (mirrors OpenEMR):
  1. add_line_item()    → encounter_billing rows (charges posted per encounter)
  2. generate_invoice() → billing table row (invoice from encounter totals)
  3. generate_claim()   → claims row (submitted to insurance)
  4. post_payment()     → claim_transactions row (payment/adjustment ledger)
"""

import uuid
import logging
from datetime import datetime, timezone, date
from typing import Optional

logger = logging.getLogger(__name__)


def _generate_claim_id() -> str:
    date_str = datetime.now().strftime("%Y%m%d")
    return f"CLM-{date_str}-{uuid.uuid4().hex[:4].upper()}"


def _generate_invoice_id() -> str:
    date_str = datetime.now().strftime("%Y%m%d")
    return f"INV-{date_str}-{uuid.uuid4().hex[:4].upper()}"


class BillingService:
    """
    Service layer for the complete hospital billing lifecycle.
    Agents call this — never touch billing tables directly.
    """

    def __init__(self):
        from app.services.supabase_client import get_supabase
        self._sb = get_supabase()

    # ── Line Items ────────────────────────────────────────────────────────────

    def add_line_item(
        self,
        encounter_id: str,
        patient_id: str,
        code_type: str,
        code: str,
        code_text: str,
        fee: float,
        units: int = 1,
        modifier: str = "",
        insurance_policy_id: Optional[str] = None,
        created_by: str = "system",
    ) -> dict:
        """
        Add a procedure/service charge to an encounter.
        Mirrors OpenEMR's addServiceLineItem() in FeeSheet.class.php.
        """
        payload = {
            "encounter_id":       encounter_id,
            "patient_id":         patient_id,
            "code_type":          code_type.upper(),
            "code":               code,
            "code_text":          code_text,
            "modifier":           modifier,
            "units":              max(1, int(units)),
            "fee":                round(float(fee), 2),
            "status":             "pending",
            "insurance_policy_id": insurance_policy_id,
            "authorized":         False,
            "created_by":         created_by,
            "created_at":         datetime.now(timezone.utc).isoformat(),
        }
        res = self._sb.table("encounter_billing").insert(payload).execute()
        if not res.data:
            raise RuntimeError(f"Failed to add line item to encounter {encounter_id}")
        logger.info("[BillingService] Added %s %s ($%.2f) to %s", code_type, code, fee, encounter_id)

        # ── Notify billing staff of new charge (global, service-layer trigger) ─
        try:
            from app.services.notification_service import notify_department
            notify_department(
                department="billing",
                title=f"New Charge Posted — {encounter_id}",
                description=(
                    f"A charge of ${round(float(fee), 2):.2f} was added to encounter {encounter_id}. "
                    f"Code: {code_type.upper()} {code} — {code_text}. "
                    f"Units: {max(1, int(units))}. Review and generate invoice when ready."
                ),
                severity="medium",
                category="billing",
                patient_id=patient_id,
                source_event_id_prefix=f"CHG:{encounter_id}:{code}",
                roles=["billing_staff", "billing_admin"],
            )
        except Exception as _notif_err:
            logger.warning("[BillingService] Charge notification failed (non-fatal): %s", _notif_err)

        return res.data[0]

    def get_line_items(self, encounter_id: str) -> list:
        """Get all billing line items for an encounter."""
        res = (
            self._sb.table("encounter_billing")
            .select("*")
            .eq("encounter_id", encounter_id)
            .execute()
        )
        return res.data or []

    def get_invoice_summary(self, encounter_id: str) -> dict:
        """
        Compute balance sheet for an encounter.
        Mirrors OpenEMR's InvoiceSummary — joins billing + ar_activity.
        """
        lines = self.get_line_items(encounter_id)
        total_charge = sum(float(l["fee"]) * int(l.get("units", 1)) for l in lines)
        paid = sum(float(l["fee"]) * int(l.get("units", 1)) for l in lines if l.get("status") == "paid")
        pending = sum(float(l["fee"]) * int(l.get("units", 1)) for l in lines if l.get("status") == "pending")
        return {
            "encounter_id":  encounter_id,
            "line_items":    len(lines),
            "total_charge":  round(total_charge, 2),
            "total_paid":    round(paid, 2),
            "total_pending": round(pending, 2),
            "balance":       round(total_charge - paid, 2),
        }

    # ── Invoice Generation ────────────────────────────────────────────────────

    def generate_invoice(self, encounter_id: str, created_by: str = "system") -> dict:
        """
        Aggregate encounter line items into a billing invoice.
        Mirrors OpenEMR's FeeSheet::closeVisit() → billing table aggregation.
        """
        summary = self.get_invoice_summary(encounter_id)
        if summary["line_items"] == 0:
            raise ValueError(f"No line items found for encounter {encounter_id}")

        # Get encounter to find patient + insurance
        enc_res = self._sb.table("encounters").select("patient_id, facility_department").eq("encounter_id", encounter_id).execute()
        if not enc_res.data:
            raise ValueError(f"Encounter {encounter_id} not found")
        enc = enc_res.data[0]

        # Check for primary insurance on patient
        ins_res = (
            self._sb.table("insurance_policies")
            .select("provider_name")
            .eq("patient_id", enc["patient_id"])
            .eq("type", "primary")
            .eq("is_active", True)
            .limit(1)
            .execute()
        )
        insurance_provider = ins_res.data[0]["provider_name"] if ins_res.data else None

        # Safe due date calculation: first day of next month (avoids day-out-of-range crash)
        today = date.today()
        if today.month == 12:
            due_date = date(today.year + 1, 1, 1).isoformat()
        else:
            due_date = date(today.year, today.month + 1, 1).isoformat()

        invoice_id = _generate_invoice_id()
        payload = {
            "invoice_id":       invoice_id,
            "patient_id":       enc["patient_id"],
            "total_amount":     summary["total_charge"],
            "status":           "pending",
            "due_date":         due_date,
            "insurance_provider": insurance_provider,
            "created_at":       datetime.now(timezone.utc).isoformat(),
        }

        # Upsert into billing table (may already have one)
        existing = self._sb.table("billing").select("invoice_id").eq("patient_id", enc["patient_id"]).execute()
        if existing.data:
            # Update existing invoice
            self._sb.table("billing").update({
                "total_amount": summary["total_charge"],
                "status": "pending",
            }).eq("patient_id", enc["patient_id"]).execute()
            payload["invoice_id"] = existing.data[0]["invoice_id"]
        else:
            self._sb.table("billing").insert(payload).execute()

        # Mark line items as billed
        self._sb.table("encounter_billing").update({
            "status": "billed",
            "billed_at": datetime.now(timezone.utc).isoformat(),
        }).eq("encounter_id", encounter_id).eq("status", "pending").execute()

        logger.info("[BillingService] Invoice %s generated for encounter %s ($%.2f)",
                    payload["invoice_id"], encounter_id, summary["total_charge"])
        return payload

    # ── Claims ────────────────────────────────────────────────────────────────

    def generate_claim(
        self,
        encounter_id: str,
        insurance_policy_id: str,
        created_by: str = "system",
    ) -> dict:
        """
        Create an insurance claim from a closed encounter.
        Mirrors OpenEMR's Claim.php — assembles billing + insurance → claim record.
        """
        # Validate encounter exists
        enc_res = self._sb.table("encounters").select("patient_id, status").eq("encounter_id", encounter_id).execute()
        if not enc_res.data:
            raise ValueError(f"Encounter {encounter_id} not found")
        enc = enc_res.data[0]

        # Validate insurance policy
        pol_res = (
            self._sb.table("insurance_policies")
            .select("*")
            .eq("policy_id", insurance_policy_id)
            .execute()
        )
        if not pol_res.data:
            raise ValueError(f"Insurance policy {insurance_policy_id} not found")

        # Calculate total from billed line items
        lines = self.get_line_items(encounter_id)
        billed = [l for l in lines if l.get("status") in ("billed", "pending")]
        if not billed:
            raise ValueError(f"No billable line items for encounter {encounter_id}")

        total_charge = sum(float(l["fee"]) * int(l.get("units", 1)) for l in billed)
        claim_id = _generate_claim_id()
        now = datetime.now(timezone.utc).isoformat()

        payload = {
            "claim_id":            claim_id,
            "encounter_id":        encounter_id,
            "patient_id":          enc["patient_id"],
            "insurance_policy_id": insurance_policy_id,
            "total_charge":        round(total_charge, 2),
            "total_paid":          0,
            "total_adjusted":      0,
            "status":              "submitted",
            "submitted_at":        now,
            "created_by":          created_by,
            "created_at":          now,
        }

        res = self._sb.table("claims").insert(payload).execute()
        if not res.data:
            raise RuntimeError(f"Failed to create claim for encounter {encounter_id}")

        # Link line items to claim's insurance policy
        self._sb.table("encounter_billing").update({
            "insurance_policy_id": insurance_policy_id,
            "status": "billed",
        }).eq("encounter_id", encounter_id).in_("status", ["pending", "billed"]).execute()

        # Populate insurance vs. patient responsibility split on the claim
        try:
            resp = self.calculate_patient_responsibility(encounter_id)
            self._sb.table("claims").update({
                "insurance_responsibility": resp.get("insurance_pays", 0),
                "patient_responsibility":   resp.get("patient_pays", 0),
            }).eq("claim_id", claim_id).execute()
        except Exception as resp_err:
            logger.warning(
                "[BillingService] Could not compute patient responsibility for claim %s: %s",
                claim_id, resp_err,
            )

        logger.info("[BillingService] Claim %s submitted for encounter %s ($%.2f)",
                    claim_id, encounter_id, total_charge)
        return res.data[0]


    def get_claims_for_patient(self, patient_id: str) -> list:
        res = (
            self._sb.table("claims")
            .select("*")
            .eq("patient_id", patient_id)
            .order("created_at", desc=True)
            .execute()
        )
        return res.data or []

    def get_claims_by_status(self, status: str) -> list:
        res = (
            self._sb.table("claims")
            .select("*")
            .eq("status", status)
            .order("created_at", desc=True)
            .execute()
        )
        return res.data or []

    # ── Payments / Adjustments ────────────────────────────────────────────────

    def post_payment(
        self,
        claim_id: str,
        amount: float,
        payer_type: str = "insurance",
        transaction_type: str = "payment",
        reason_code: str = "",
        remark_code: str = "",
        notes: str = "",
        posted_by: str = "system",
    ) -> dict:
        """
        Post a payment or adjustment to a claim.
        Mirrors OpenEMR's ar_activity table — the financial ledger.
        """
        # Validate claim
        claim_res = self._sb.table("claims").select("*").eq("claim_id", claim_id).execute()
        if not claim_res.data:
            raise ValueError(f"Claim {claim_id} not found")
        claim = claim_res.data[0]

        now = datetime.now(timezone.utc).isoformat()
        txn_payload = {
            "claim_id":        claim_id,
            "transaction_type": transaction_type,
            "amount":          round(float(amount), 2),
            "reason_code":     reason_code,
            "remark_code":     remark_code,
            "payer_type":      payer_type,
            "posted_at":       now,
            "posted_by":       posted_by,
            "notes":           notes,
        }
        self._sb.table("claim_transactions").insert(txn_payload).execute()

        # Update claim totals
        if transaction_type == "payment":
            new_paid = float(claim["total_paid"]) + float(amount)
            update = {"total_paid": round(new_paid, 2)}
        else:
            new_adj = float(claim["total_adjusted"]) + float(amount)
            update = {"total_adjusted": round(new_adj, 2)}

        # Check if fully paid
        new_paid_total = float(claim["total_paid"]) + (float(amount) if transaction_type == "payment" else 0)
        new_adj_total = float(claim["total_adjusted"]) + (float(amount) if transaction_type != "payment" else 0)
        balance = float(claim["total_charge"]) - new_paid_total - new_adj_total
        if balance <= 0:
            update["status"] = "paid"
            update["adjudicated_at"] = now
        elif new_paid_total > 0:
            update["status"] = "partial"

        res = self._sb.table("claims").update(update).eq("claim_id", claim_id).execute()
        logger.info("[BillingService] Posted %s $%.2f to claim %s (balance: $%.2f)",
                    transaction_type, amount, claim_id, max(0, balance))
        return res.data[0] if res.data else {}

    def get_claim_transactions(self, claim_id: str) -> list:
        res = (
            self._sb.table("claim_transactions")
            .select("*")
            .eq("claim_id", claim_id)
            .order("posted_at", desc=True)
            .execute()
        )
        return res.data or []

    # ── Claim Status Machine ─────────────────────────────────────────────────

    # Valid status transitions per the billing blueprint lifecycle
    _VALID_TRANSITIONS = {
        "draft":      {"submitted"},
        "submitted":  {"in_review", "approved", "denied"},
        "in_review":  {"approved", "denied"},
        "approved":   {"paid", "partial", "closed"},
        "denied":     {"appealed", "closed"},
        "partial":    {"paid", "closed", "denied"},
        "appealed":   {"approved", "denied", "closed"},
        "paid":       {"closed"},
        "closed":     set(),  # terminal state
    }

    def update_claim_status(
        self,
        claim_id: str,
        new_status: str,
        changed_by: str = "system",
        notes: str = "",
    ) -> dict:
        """
        Transition a claim through the lifecycle state machine.
        Validates the transition, records history, and updates the claim.
        """
        new_status = new_status.lower()

        # Fetch current claim
        claim_res = self._sb.table("claims").select("*").eq("claim_id", claim_id).execute()
        if not claim_res.data:
            raise ValueError(f"Claim {claim_id} not found")
        claim = claim_res.data[0]
        old_status = claim["status"]

        # Validate transition
        allowed = self._VALID_TRANSITIONS.get(old_status, set())
        if new_status not in allowed:
            raise ValueError(
                f"Invalid transition: {old_status} -> {new_status}. "
                f"Allowed transitions from '{old_status}': {sorted(allowed)}"
            )

        now = datetime.now(timezone.utc).isoformat()
        update = {"status": new_status}

        # Set timestamps for key states
        if new_status == "submitted":
            update["submitted_at"] = now
        elif new_status in ("approved", "denied", "paid"):
            update["adjudicated_at"] = now

        self._sb.table("claims").update(update).eq("claim_id", claim_id).execute()

        # Record in status history
        self._sb.table("claim_status_history").insert({
            "claim_id":   claim_id,
            "old_status": old_status,
            "new_status": new_status,
            "changed_by": changed_by,
            "changed_at": now,
            "notes":      notes,
        }).execute()

        logger.info(
            "[BillingService] Claim %s: %s -> %s (by %s)",
            claim_id, old_status, new_status, changed_by,
        )
        return {"claim_id": claim_id, "old_status": old_status, "new_status": new_status}

    def get_claim_status_history(self, claim_id: str) -> list:
        """Get full status transition history for a claim."""
        res = (
            self._sb.table("claim_status_history")
            .select("*")
            .eq("claim_id", claim_id)
            .order("changed_at", desc=True)
            .execute()
        )
        return res.data or []

    # ── Patient Responsibility Calculation ────────────────────────────────────

    def calculate_patient_responsibility(self, encounter_id: str) -> dict:
        """
        Calculate patient vs insurance responsibility for an encounter.
        Uses the patient's primary insurance policy deductible, copay,
        and coinsurance to split the total charge.

        Returns:
            {
                "total_charge": float,
                "copay": float,
                "deductible_applied": float,
                "coinsurance_patient": float,
                "insurance_pays": float,
                "patient_pays": float,
            }
        """
        summary = self.get_invoice_summary(encounter_id)
        total = summary["total_charge"]

        # Get patient from encounter
        enc_res = self._sb.table("encounters").select("patient_id").eq("encounter_id", encounter_id).execute()
        if not enc_res.data:
            return {"total_charge": total, "copay": 0, "deductible_applied": 0,
                    "coinsurance_patient": 0, "insurance_pays": 0, "patient_pays": total}

        patient_id = enc_res.data[0]["patient_id"]

        # Get primary insurance
        ins_res = (
            self._sb.table("insurance_policies")
            .select("*")
            .eq("patient_id", patient_id)
            .eq("type", "primary")
            .eq("is_active", True)
            .limit(1)
            .execute()
        )

        if not ins_res.data:
            # No insurance — patient pays everything
            return {"total_charge": total, "copay": 0, "deductible_applied": 0,
                    "coinsurance_patient": 0, "insurance_pays": 0, "patient_pays": total}

        policy = ins_res.data[0]
        copay = float(policy.get("copay", 0))
        deductible = float(policy.get("deductible", 0))
        deductible_met = float(policy.get("deductible_met", 0))
        coinsurance_pct = float(policy.get("coinsurance_pct", 20))
        oop_max = float(policy.get("oop_max", 0))
        oop_spent = float(policy.get("oop_spent", 0))

        # Step 1: Subtract copay from total
        remaining = max(0, total - copay)

        # Step 2: Apply remaining deductible
        deductible_remaining = max(0, deductible - deductible_met)
        deductible_applied = min(remaining, deductible_remaining)
        remaining -= deductible_applied

        # Step 3: Apply coinsurance on remaining
        coinsurance_patient = round(remaining * (coinsurance_pct / 100), 2)
        insurance_pays = round(remaining - coinsurance_patient, 2)

        # Step 4: Patient total
        patient_pays = round(copay + deductible_applied + coinsurance_patient, 2)

        # Step 5: Check OOP max
        if oop_max > 0:
            total_oop = oop_spent + patient_pays
            if total_oop > oop_max:
                excess = total_oop - oop_max
                patient_pays = max(0, patient_pays - excess)
                insurance_pays += excess

        return {
            "total_charge":       round(total, 2),
            "copay":              round(copay, 2),
            "deductible_applied": round(deductible_applied, 2),
            "coinsurance_patient": round(coinsurance_patient, 2),
            "insurance_pays":     round(insurance_pays, 2),
            "patient_pays":       round(patient_pays, 2),
            "policy_id":          policy.get("policy_id"),
        }

    # ── EOB / Remittance Advice Data ─────────────────────────────────────────

    def generate_eob_data(self, claim_id: str) -> dict:
        """
        Generate structured Explanation of Benefits data for a claim.
        Used by PDF service to render EOB documents.
        """
        # Get claim
        claim_res = self._sb.table("claims").select("*").eq("claim_id", claim_id).execute()
        if not claim_res.data:
            raise ValueError(f"Claim {claim_id} not found")
        claim = claim_res.data[0]

        # Get patient
        patient_res = (
            self._sb.table("patients")
            .select("patient_id, full_name, dob, gender, address")
            .eq("patient_id", claim["patient_id"])
            .execute()
        )
        patient = patient_res.data[0] if patient_res.data else {}

        # Get insurance policy
        policy = {}
        if claim.get("insurance_policy_id"):
            pol_res = (
                self._sb.table("insurance_policies")
                .select("*")
                .eq("policy_id", claim["insurance_policy_id"])
                .execute()
            )
            policy = pol_res.data[0] if pol_res.data else {}

        # Get line items
        lines = self.get_line_items(claim["encounter_id"])

        # Get transactions
        transactions = self.get_claim_transactions(claim_id)

        # Get denials
        try:
            denial_res = (
                self._sb.table("claim_denials")
                .select("*")
                .eq("claim_id", claim_id)
                .execute()
            )
            denials = denial_res.data or []
        except Exception:
            denials = []

        # Get status history
        history = self.get_claim_status_history(claim_id)

        return {
            "claim":        claim,
            "patient":      patient,
            "policy":       policy,
            "line_items":   lines,
            "transactions": transactions,
            "denials":      denials,
            "history":      history,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }


# Singleton
billing_service = BillingService()
