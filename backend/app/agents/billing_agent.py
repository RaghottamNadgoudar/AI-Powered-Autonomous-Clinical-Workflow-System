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

from app.core.llm.agent_llm import parse_agent_action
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
        action    = (task.get("action") or "").strip()
        context   = task.get("context") or {}
        user_role = task.get("user_role", "")
        user_id   = task.get("user_id", "unknown")
        user_dept = task.get("user_department", "")

        # Wizard continuation — skip LLM parse
        session_id = context.get("session_id", "")
        if session_id and session_id in _BILLING_SESSIONS:
            return self._continue_session(session_id, context, user_id)

        parsed = parse_agent_action(
            action=action,
            user_role=user_role,
            user_department=user_dept,
            agent_name="BillingAgent",
            available_intents=[
                {"name": "view",            "description": "View/show billing records, invoices, balance, or financial summary for a patient or encounter"},
                {"name": "add_charge",      "description": "Add a procedure charge or line item to an encounter"},
                {"name": "generate_invoice","description": "Generate/create/finalize an invoice for an encounter"},
                {"name": "submit_claim",    "description": "Submit/file an insurance claim for an encounter"},
                {"name": "post_payment",    "description": "Post/record a payment received against a claim"},
                {"name": "view_claims",     "description": "Show/list/check status of insurance claims"},
                {"name": "insurance",       "description": "Add or view insurance policy/coverage for a patient"},
            ],
            rbac_rules=[
                {"intent": "view",             "allowed_roles": list(CAN_VIEW)},
                {"intent": "add_charge",       "allowed_roles": list(CAN_CHARGE)},
                {"intent": "generate_invoice", "allowed_roles": list(CAN_INVOICE)},
                {"intent": "submit_claim",     "allowed_roles": list(CAN_INVOICE)},
                {"intent": "post_payment",     "allowed_roles": list(CAN_PAYMENT)},
                {"intent": "view_claims",      "allowed_roles": list(CAN_VIEW)},
                {"intent": "insurance",        "allowed_roles": list(CAN_VIEW)},
            ],
        )

        intent      = parsed["intent"]
        entities    = parsed.get("entities", {})
        rbac_ok     = parsed.get("rbac_allowed", False)
        rbac_reason = parsed.get("rbac_reason", "")

        if not rbac_ok:
            return self._error(f"Access denied: {rbac_reason}")

        if intent == "view":
            return self._handle_view(entities, context, user_role, user_dept)
        if intent == "add_charge":
            return self._handle_add_charge(entities, context, user_id)
        if intent == "generate_invoice":
            return self._handle_generate_invoice(entities, context, user_id)
        if intent == "submit_claim":
            return self._handle_submit_claim(entities, context, user_id)
        if intent == "post_payment":
            return self._handle_post_payment(entities, context, user_id)
        if intent == "view_claims":
            return self._handle_claims_view(entities, context, user_role)
        if intent == "insurance":
            return self._handle_insurance(entities, context, user_role, user_id)

        return self._success(
            {"hint": "Try: 'show billing for ENC-...', 'generate invoice for ENC-...', 'post payment to CLM-...'"},
            "Billing Agent ready. I manage charges, invoices, claims, and payments.",
        )

    def _continue_session(self, session_id: str, context: dict, user_id: str) -> dict:
        """Continue an active billing wizard session."""
        return self._success({}, "Session continuation — please re-state your billing action.")

    # ── View handlers ─────────────────────────────────────────────────────────

    def _handle_view(self, entities: dict, context: dict, user_role: str, user_dept: str) -> dict:
        if user_role not in CAN_VIEW:
            return self._error("Access denied: financial data is restricted to Board, CMO, Admin, and Doctors.")
        from app.services.billing_service import BillingService
        svc = BillingService()

        enc_id = entities.get("encounter_id") or context.get("encounter_id")
        pid    = entities.get("patient_id") or context.get("patient_id")

        if enc_id:
            summary = svc.get_invoice_summary(enc_id)
            msg = (
                f"Billing summary for {enc_id}:\n"
                f"  Line items : {summary['line_items']}\n"
                f"  Total charge: ${summary['total_charge']:.2f}\n"
                f"  Total paid  : ${summary['total_paid']:.2f}\n"
                f"  Pending     : ${summary['total_pending']:.2f}\n"
                f"  Balance     : ${summary['balance']:.2f}"
            )
            return self._success(summary, msg)

        if pid:
            res = svc._sb.table("billing").select("*").eq("patient_id", pid).execute()
            records = res.data or []
            if not records:
                return self._success({"records": []}, f"No billing records found for patient {pid}.")
            msg = f"Billing records for patient {pid}:\n"
            for r in records:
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

    def _handle_claims_view(self, entities: dict, context: dict, user_role: str) -> dict:
        if user_role not in CAN_VIEW:
            return self._error("Access denied: cannot view claims.")
        from app.services.billing_service import BillingService
        svc = BillingService()

        pid    = entities.get("patient_id") or context.get("patient_id")
        clm_id = entities.get("claim_id") or context.get("claim_id")
        status_map = {"submitted": "submitted", "denied": "denied", "paid": "paid", "pending": "draft"}

        if clm_id:
            res = svc._sb.table("claims").select("*").eq("claim_id", clm_id).execute()
            claim = res.data[0] if res.data else None
            if not claim:
                return self._error(f"Claim {clm_id} not found.")
            txns = svc.get_claim_transactions(clm_id)
            msg = self._format_claim(claim)
            if txns:
                msg += f"\n\nTransactions ({len(txns)}):\n"
                for t in txns[:5]:
                    msg += f"  • {t['transaction_type']} ${float(t['amount']):.2f} by {t['payer_type']} on {t['posted_at'][:10]}\n"
            return self._success({"claim": claim, "transactions": txns}, msg)

        if pid:
            claims = svc.get_claims_for_patient(pid)
            if not claims:
                return self._success({"claims": []}, f"No claims found for patient {pid}.")
            msg = f"Claims for patient {pid} ({len(claims)} total):\n"
            for c in claims[:5]:
                msg += f"  • {c['claim_id']} | {c['status'].upper()} | ${float(c.get('total_charge', 0)):.2f}\n"
            return self._success({"claims": claims}, msg)

        # Check status from entities free_text
        free_text = (entities.get("free_text") or "").lower()
        for kw, status in status_map.items():
            if kw in free_text:
                claims = svc.get_claims_by_status(status)
                msg = f"Claims with status '{status}' ({len(claims)}):\n"
                for c in claims[:10]:
                    msg += f"  • {c['claim_id']} | Patient: {c['patient_id']} | ${float(c.get('total_charge', 0)):.2f}\n"
                return self._success({"claims": claims}, msg)

        return self._error("Please specify a patient ID, claim ID, or status filter.")


    # ── Charge entry ──────────────────────────────────────────────────────────

    def _handle_add_charge(self, entities: dict, context: dict, user_id: str) -> dict:
        enc_id     = entities.get("encounter_id") or context.get("encounter_id")
        code       = entities.get("code") or context.get("code", "")
        fee        = float(entities.get("amount") or context.get("fee", 0))
        units      = int(context.get("units", 1))
        patient_id = entities.get("patient_id") or context.get("patient_id", "")
        code_text  = context.get("code_text", f"Procedure {code}")

        if not enc_id:
            return self._error("Please specify the encounter ID (e.g. ENC-20260508-AB12).")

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

    def _handle_generate_invoice(self, entities: dict, context: dict, user_id: str) -> dict:
        enc_id = entities.get("encounter_id") or context.get("encounter_id")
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

    def _handle_submit_claim(self, entities: dict, context: dict, user_id: str) -> dict:
        enc_id = entities.get("encounter_id") or context.get("encounter_id")
        pol_id = entities.get("policy_id") or context.get("insurance_policy_id")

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

    def _handle_post_payment(self, entities: dict, context: dict, user_id: str) -> dict:
        clm_id = entities.get("claim_id") or context.get("claim_id")
        if not clm_id:
            return self._error("Please specify the claim ID (e.g. CLM-20260508-XXXX).")
        amount     = float(entities.get("amount") or context.get("amount", 0))
        free_text  = (entities.get("free_text") or "").lower()
        payer_type = "patient" if "patient" in free_text else "insurance"
        txn_type   = "adjustment" if "adjust" in free_text else "payment"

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

    def _handle_insurance(self, entities: dict, context: dict, user_role: str, user_id: str) -> dict:
        from app.services.insurance_service import InsuranceService
        svc = InsuranceService()
        pid       = entities.get("patient_id") or context.get("patient_id")
        free_text = (entities.get("free_text") or "").lower()
        is_view   = "show" in free_text or "view" in free_text or "coverage" in free_text or not pid
        is_add    = "add" in free_text or not is_view
        if is_view:
            if not pid:
                return self._error("Please specify a patient ID.")
            summary = svc.format_coverage_summary(pid)
            return self._success({"patient_id": pid, "policies": svc.get_active_policies(pid)}, summary)

        if is_add and user_role in CAN_INVOICE:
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
