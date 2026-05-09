"""
Billing Agent — Charge entry, invoice generation, claims, and payment posting.

Replaces the mock FinanceAgent with real DB-backed billing operations.

RBAC:
  View billing/claims   : board, cmo, admin, doctor (own patients)
  Add charges           : doctor, admin
  Generate invoice/claim: admin, board
  Post payment          : admin, board
  Write-off             : board only

Handles both direct commands and conversational workflows.
"""

import re
import logging
from datetime import datetime, timezone

from app.agents.base_agent import BaseAgent
from app.core.auth.rbac import HospitalRole

logger = logging.getLogger(__name__)

# ── RBAC sets ─────────────────────────────────────────────────────────────────
CAN_VIEW    = {HospitalRole.BOARD.value, HospitalRole.CMO.value,
               HospitalRole.ADMIN.value, HospitalRole.DOCTOR.value,
               HospitalRole.RECEPTIONIST.value}
CAN_CHARGE  = {HospitalRole.DOCTOR.value, HospitalRole.ADMIN.value,
               HospitalRole.RECEPTIONIST.value}
CAN_INVOICE = {HospitalRole.ADMIN.value, HospitalRole.BOARD.value}
CAN_PAYMENT = {HospitalRole.ADMIN.value, HospitalRole.BOARD.value}

# Session store for multi-step billing wizard flows
from app.services.wizard_session_store import WizardSessionStore
_BILLING_SESSIONS = WizardSessionStore("billing")


CAN_WRITEOFF = {HospitalRole.BOARD.value}


class BillingAgent(BaseAgent):
    """
    Billing Agent — full hospital billing lifecycle.
    All DB operations delegated to BillingService and InsuranceService.
    """

    def __init__(self):
        super().__init__(department="billing", name="Billing Agent")

    def handle(self, task: dict) -> dict:
        action    = task.get("action", "").lower()
        context   = task.get("context", {})
        user_role = task.get("user_role", "")
        user_id   = task.get("user_id", "unknown")
        user_dept = task.get("user_department", "")

        # ── Add charge / procedure (BEFORE view — contains overlapping keywords) ─
        if any(k in action for k in ["add charge", "add procedure", "post charge",
                                      "add billing", "procedure code"]):
            if user_role not in CAN_CHARGE:
                return self._error(
                    f"Access denied: {user_role} cannot post charges. "
                    "Requires doctor or admin role."
                )
            return self._handle_add_charge(action, context, user_id)

        # ── Generate invoice (BEFORE view — 'invoice' is also a view keyword) ────
        if any(k in action for k in ["generate invoice", "create invoice",
                                      "finalize invoice"]):
            if user_role not in CAN_INVOICE:
                return self._error(f"Access denied: {user_role} cannot generate invoices.")
            return self._handle_generate_invoice(action, context, user_id)

        # ── Submit claim (BEFORE view — 'claim' is also a view keyword) ───────
        if any(k in action for k in ["submit claim", "generate claim", "file claim",
                                      "insurance claim"]):
            if user_role not in CAN_INVOICE:
                return self._error(f"Access denied: {user_role} cannot submit insurance claims.")
            return self._handle_submit_claim(action, context, user_id)

        # ── Post payment ───────────────────────────────────────────────────
        if any(k in action for k in ["post payment", "record payment", "payment received",
                                      "insurance payment"]):
            if user_role not in CAN_PAYMENT:
                return self._error(f"Access denied: {user_role} cannot post payments.")
            return self._handle_post_payment(action, context, user_id)

        # ── View billing / invoice summary ─────────────────────────────────
        if any(k in action for k in ["show billing", "view billing", "billing for",
                                      "invoice", "summary", "balance"]):
            return self._handle_view(action, context, user_role, user_dept)

        # ── Show claims ────────────────────────────────────────────────────
        if any(k in action for k in ["show claim", "list claim", "claim status",
                                      "claims for"]):
            return self._handle_claims_view(action, context, user_role)

        # ── Insurance policy management ────────────────────────────────────
        if any(k in action for k in ["add insurance", "insurance policy",
                                      "coverage for", "show insurance"]):
            return self._handle_insurance(action, context, user_role, user_id)

        # ── Budget overview (legacy FinanceAgent compat) ───────────────────
        if any(k in action for k in ["budget", "finance", "revenue", "cost"]):
            return self._handle_view(action, context, user_role, user_dept)

        return self._success(
            {"hint": "Say 'show billing for ENC-...', 'add charge to ENC-...', "
                     "'generate invoice for ENC-...', 'submit claim for ENC-...', "
                     "or 'post payment to CLM-...'"},
            "Billing Agent ready. I manage charges, invoices, claims, and payments.",
        )

    # ── View handlers ─────────────────────────────────────────────────────────

    def _handle_view(self, action: str, context: dict, user_role: str, user_dept: str) -> dict:
        if user_role not in CAN_VIEW:
            return self._error(
                "Access denied: financial data is restricted to Board, CMO, Admin, and Doctors."
            )
        from app.services.billing_service import BillingService
        svc = BillingService()

        # Encounter-specific summary
        enc_match = re.search(r'ENC-\d{8}-[A-Z0-9]+', action.upper())
        if enc_match:
            summary = svc.get_invoice_summary(enc_match.group())
            msg = (
                f"Billing summary for {enc_match.group()}:\n"
                f"  Line items : {summary['line_items']}\n"
                f"  Total charge: ${summary['total_charge']:.2f}\n"
                f"  Total paid  : ${summary['total_paid']:.2f}\n"
                f"  Pending     : ${summary['total_pending']:.2f}\n"
                f"  Balance     : ${summary['balance']:.2f}"
            )
            return self._success(summary, msg)

        # Patient-specific billing
        pat_match = re.search(r'P-\d+', action.upper())
        if pat_match:
            pid = pat_match.group()
            res = svc._sb.table("billing").select("*").eq("patient_id", pid).execute()
            records = res.data or []
            if not records:
                return self._success({"records": []}, f"No billing records found for patient {pid}.")
            msg = f"Billing records for patient {pid}:\n"
            for r in records:
                # Board sees all details; others see summary
                if user_role == HospitalRole.BOARD.value:
                    msg += f"  • {r['invoice_id']} | ${r.get('total_amount', 0):.2f} | {r.get('status', 'unknown')}\n"
                else:
                    msg += f"  • Invoice ${r.get('total_amount', 0):.2f} | Status: {r.get('status', 'unknown')}\n"
            return self._success({"records": records}, msg)

        # General overview from billing table
        try:
            res = svc._sb.table("billing").select("*").execute()
            records = res.data or []
            total = sum(float(r.get("total_amount", 0)) for r in records)
            pending_count = sum(1 for r in records if r.get("status") == "pending")
            paid_count = sum(1 for r in records if r.get("status") == "paid")
            msg = (
                f"Billing Overview\n"
                f"  Total invoices : {len(records)}\n"
                f"  Total revenue  : ${total:,.2f}\n"
                f"  Pending        : {pending_count}\n"
                f"  Paid           : {paid_count}"
            )
            return self._success({"records": records, "total": total}, msg)
        except Exception as e:
            return self._error(f"Could not retrieve billing data: {e}")

    def _handle_claims_view(self, action: str, context: dict, user_role: str) -> dict:
        if user_role not in CAN_VIEW:
            return self._error("Access denied: cannot view claims.")
        from app.services.billing_service import BillingService
        svc = BillingService()

        pat_match = re.search(r'P-\d+', action.upper())
        clm_match = re.search(r'CLM-\d{8}-[A-Z0-9]+', action.upper())
        status_map = {"submitted": "submitted", "denied": "denied",
                      "paid": "paid", "pending": "draft"}

        if clm_match:
            res = svc._sb.table("claims").select("*").eq("claim_id", clm_match.group()).execute()
            claim = res.data[0] if res.data else None
            if not claim:
                return self._error(f"Claim {clm_match.group()} not found.")
            txns = svc.get_claim_transactions(clm_match.group())
            msg = self._format_claim(claim)
            if txns:
                msg += f"\n\nTransactions ({len(txns)}):\n"
                for t in txns[:5]:
                    msg += f"  • {t['transaction_type']} ${float(t['amount']):.2f} by {t['payer_type']} on {t['posted_at'][:10]}\n"
            return self._success({"claim": claim, "transactions": txns}, msg)

        if pat_match:
            claims = svc.get_claims_for_patient(pat_match.group())
            if not claims:
                return self._success({"claims": []}, f"No claims found for patient {pat_match.group()}.")
            msg = f"Claims for patient {pat_match.group()} ({len(claims)} total):\n"
            for c in claims[:5]:
                msg += f"  • {c['claim_id']} | {c['status'].upper()} | ${float(c.get('total_charge', 0)):.2f}\n"
            return self._success({"claims": claims}, msg)

        # Check status filter in action
        for kw, status in status_map.items():
            if kw in action:
                claims = svc.get_claims_by_status(status)
                msg = f"Claims with status '{status}' ({len(claims)}):\n"
                for c in claims[:10]:
                    msg += f"  • {c['claim_id']} | Patient: {c['patient_id']} | ${float(c.get('total_charge', 0)):.2f}\n"
                return self._success({"claims": claims}, msg)

        return self._error("Please specify a patient ID, claim ID, or status filter.")

    # ── Charge entry ──────────────────────────────────────────────────────────

    def _handle_add_charge(self, action: str, context: dict, user_id: str) -> dict:
        enc_match = re.search(r'ENC-\d{8}-[A-Z0-9]+', action.upper())
        enc_id = enc_match.group() if enc_match else context.get("encounter_id")
        if not enc_id:
            return self._error("Please specify the encounter ID (e.g. ENC-20260508-AB12).")

        # Extract CPT/procedure code from action or context
        cpt_match = re.search(r'\b\d{5}\b', action)
        code = cpt_match.group() if cpt_match else context.get("code", "")
        code_text = context.get("code_text", f"Procedure {code}")
        fee = float(context.get("fee", 0))
        units = int(context.get("units", 1))
        pat_match = re.search(r'P-\d+', action.upper())
        patient_id = pat_match.group() if pat_match else context.get("patient_id", "")

        if not code:
            return self._error(
                "Please provide a procedure code. "
                "Example: 'add charge 99213 $150 to ENC-20260508-AB12'"
            )

        # Extract fee — prefer $-prefixed amounts to avoid capturing CPT code
        if fee == 0:
            # First try explicit dollar amount (e.g. "$150", "$150.00")
            dollar_match = re.search(r'\$(\d+(?:\.\d{1,2})?)', action)
            if dollar_match:
                fee = float(dollar_match.group(1))
            else:
                # Fallback: look for a number that is NOT the CPT code
                all_nums = re.findall(r'\b(\d+(?:\.\d{1,2})?)\b', action)
                for n in all_nums:
                    if n != code and float(n) > 0:
                        fee = float(n)
                        break

        if not patient_id:
            # Look up patient from encounter
            try:
                from app.services.supabase_client import get_supabase
                sb = get_supabase()
                res = sb.table("encounters").select("patient_id").eq("encounter_id", enc_id).execute()
                if res.data:
                    patient_id = res.data[0]["patient_id"]
            except Exception:
                pass

        if not patient_id:
            return self._error("Could not determine patient for this encounter. Provide a patient ID.")

        try:
            from app.services.billing_service import BillingService
            svc = BillingService()
            item = svc.add_line_item(
                encounter_id = enc_id,
                patient_id   = patient_id,
                code_type    = "CPT",
                code         = code,
                code_text    = code_text,
                fee          = fee,
                units        = units,
                created_by   = user_id,
            )
            return self._success(
                {"line_item_id": item["id"], "encounter_id": enc_id, "code": code, "fee": fee},
                f"Charge added to encounter {enc_id}:\n"
                f"  Code: {code} — {code_text}\n"
                f"  Fee : ${fee:.2f} x {units} unit(s) = ${fee * units:.2f}"
            )
        except Exception as e:
            return self._error(f"Failed to add charge: {e}")

    # ── Invoice ────────────────────────────────────────────────────────────────

    def _handle_generate_invoice(self, action: str, context: dict, user_id: str) -> dict:
        enc_match = re.search(r'ENC-\d{8}-[A-Z0-9]+', action.upper())
        enc_id = enc_match.group() if enc_match else context.get("encounter_id")
        if not enc_id:
            return self._error("Please specify the encounter ID to invoice.")
        try:
            from app.services.billing_service import BillingService
            svc = BillingService()
            invoice = svc.generate_invoice(enc_id, created_by=user_id)
            return self._success(
                invoice,
                f"Invoice generated!\n"
                f"  Invoice ID   : {invoice['invoice_id']}\n"
                f"  Patient      : {invoice['patient_id']}\n"
                f"  Total Amount : ${float(invoice['total_amount']):.2f}\n"
                f"  Insurance    : {invoice.get('insurance_provider') or 'Self-pay'}\n"
                f"  Status       : PENDING"
            )
        except (ValueError, RuntimeError) as e:
            return self._error(str(e))

    # ── Claims ────────────────────────────────────────────────────────────────

    def _handle_submit_claim(self, action: str, context: dict, user_id: str) -> dict:
        enc_match = re.search(r'ENC-\d{8}-[A-Z0-9]+', action.upper())
        pol_match = re.search(r'POL-[A-Z0-9]+', action.upper())
        enc_id  = enc_match.group() if enc_match else context.get("encounter_id")
        pol_id  = pol_match.group() if pol_match else context.get("insurance_policy_id")

        if not enc_id:
            return self._error("Please specify the encounter ID.")
        if not pol_id:
            # Try to find primary insurance for patient
            try:
                from app.services.supabase_client import get_supabase
                from app.services.insurance_service import InsuranceService
                sb = get_supabase()
                enc_res = sb.table("encounters").select("patient_id").eq("encounter_id", enc_id).execute()
                if enc_res.data:
                    ins_svc = InsuranceService()
                    policy = ins_svc.get_primary_policy(enc_res.data[0]["patient_id"])
                    if policy:
                        pol_id = policy["policy_id"]
            except Exception:
                pass

        if not pol_id:
            return self._error(
                "Please specify an insurance policy ID (e.g. POL-ABCDEF), "
                "or add insurance coverage for this patient first."
            )

        try:
            from app.services.billing_service import BillingService
            svc = BillingService()
            claim = svc.generate_claim(enc_id, pol_id, created_by=user_id)
            return self._success(
                claim,
                f"Insurance claim submitted!\n"
                f"  Claim ID  : {claim['claim_id']}\n"
                f"  Encounter : {enc_id}\n"
                f"  Patient   : {claim['patient_id']}\n"
                f"  Total     : ${float(claim['total_charge']):.2f}\n"
                f"  Status    : SUBMITTED"
            )
        except (ValueError, RuntimeError) as e:
            return self._error(str(e))

    # ── Payments ──────────────────────────────────────────────────────────────

    def _handle_post_payment(self, action: str, context: dict, user_id: str) -> dict:
        clm_match = re.search(r'CLM-\d{8}-[A-Z0-9]+', action.upper())
        clm_id = clm_match.group() if clm_match else context.get("claim_id")
        if not clm_id:
            return self._error("Please specify the claim ID (e.g. CLM-20260508-XXXX).")

        # Extract amount
        amt_match = re.search(r'\$?(\d+(?:\.\d{1,2})?)', action)
        amount = float(amt_match.group(1)) if amt_match else float(context.get("amount", 0))
        if amount <= 0:
            return self._error("Please specify the payment amount (e.g. '$500' or '500.00').")

        payer_type = "insurance"
        if "patient" in action:
            payer_type = "patient"
        txn_type = "adjustment" if "adjust" in action else "payment"

        try:
            from app.services.billing_service import BillingService
            svc = BillingService()
            updated_claim = svc.post_payment(
                claim_id  = clm_id,
                amount    = amount,
                payer_type = payer_type,
                transaction_type = txn_type,
                posted_by = user_id,
            )
            balance = float(updated_claim.get("total_charge", 0)) - \
                      float(updated_claim.get("total_paid", 0)) - \
                      float(updated_claim.get("total_adjusted", 0))
            return self._success(
                updated_claim,
                f"Payment posted to claim {clm_id}:\n"
                f"  Amount  : ${amount:.2f} ({payer_type})\n"
                f"  Status  : {updated_claim.get('status', 'unknown').upper()}\n"
                f"  Balance : ${max(0, balance):.2f}"
            )
        except (ValueError, RuntimeError) as e:
            return self._error(str(e))

    # ── Insurance management ──────────────────────────────────────────────────

    def _handle_insurance(self, action: str, context: dict, user_role: str, user_id: str) -> dict:
        from app.services.insurance_service import InsuranceService
        svc = InsuranceService()

        pat_match = re.search(r'P-\d+', action.upper())
        pid = pat_match.group() if pat_match else context.get("patient_id")

        if "show" in action or "view" in action or "coverage" in action:
            if not pid:
                return self._error("Please specify a patient ID.")
            summary = svc.format_coverage_summary(pid)
            return self._success(
                {"patient_id": pid, "policies": svc.get_active_policies(pid)},
                summary
            )

        if "add" in action and user_role in CAN_INVOICE:
            provider = context.get("provider_name", "")
            policy_no = context.get("policy_number", "")
            if not pid or not provider or not policy_no:
                return self._error(
                    "To add insurance, provide: patient ID, provider name, and policy number. "
                    "Example context: {patient_id, provider_name, policy_number}"
                )
            try:
                policy = svc.add_policy(
                    patient_id    = pid,
                    provider_name = provider,
                    policy_number = policy_no,
                    policy_type   = context.get("type", "primary"),
                    plan_name     = context.get("plan_name", ""),
                    copay         = float(context.get("copay", 0)),
                    created_by    = user_id,
                )
                return self._success(
                    policy,
                    f"Insurance policy added for patient {pid}:\n"
                    f"  Policy ID : {policy['policy_id']}\n"
                    f"  Provider  : {provider}\n"
                    f"  Type      : {policy.get('type', 'primary').title()}\n"
                    f"  Policy #  : {policy_no}"
                )
            except Exception as e:
                return self._error(f"Failed to add insurance: {e}")

        return self._error("Please specify 'show insurance for P-XXXX' or 'add insurance for P-XXXX'.")

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _format_claim(self, c: dict) -> str:
        balance = float(c.get("total_charge", 0)) - float(c.get("total_paid", 0)) - float(c.get("total_adjusted", 0))
        return (
            f"Claim: {c['claim_id']}\n"
            f"  Patient   : {c['patient_id']}\n"
            f"  Encounter : {c['encounter_id']}\n"
            f"  Status    : {c['status'].upper()}\n"
            f"  Charge    : ${float(c.get('total_charge', 0)):.2f}\n"
            f"  Paid      : ${float(c.get('total_paid', 0)):.2f}\n"
            f"  Adjusted  : ${float(c.get('total_adjusted', 0)):.2f}\n"
            f"  Balance   : ${max(0, balance):.2f}"
        )


# Singleton
billing_agent = BillingAgent()
