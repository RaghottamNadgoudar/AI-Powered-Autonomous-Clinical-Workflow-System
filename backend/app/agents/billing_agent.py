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
               HospitalRole.RECEPTIONIST.value,
               HospitalRole.BILLING_STAFF.value, HospitalRole.BILLING_ADMIN.value,
               HospitalRole.BILLING_READONLY.value}
CAN_CHARGE  = {HospitalRole.DOCTOR.value, HospitalRole.ADMIN.value,
               HospitalRole.RECEPTIONIST.value,
               HospitalRole.BILLING_STAFF.value, HospitalRole.BILLING_ADMIN.value}
CAN_INVOICE = {HospitalRole.ADMIN.value, HospitalRole.BOARD.value,
               HospitalRole.BILLING_STAFF.value, HospitalRole.BILLING_ADMIN.value}
CAN_PAYMENT = {HospitalRole.ADMIN.value, HospitalRole.BOARD.value,
               HospitalRole.BILLING_ADMIN.value}
CAN_PA      = {HospitalRole.BILLING_STAFF.value, HospitalRole.BILLING_ADMIN.value,
               HospitalRole.DOCTOR.value}
CAN_DENIAL  = {HospitalRole.BILLING_ADMIN.value, HospitalRole.BOARD.value}
CAN_FORMS   = {HospitalRole.BILLING_STAFF.value, HospitalRole.BILLING_ADMIN.value,
               HospitalRole.BILLING_READONLY.value, HospitalRole.ADMIN.value}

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
                {"name": "view",              "description": "View/show billing records, invoices, balance, or financial summary for a patient or encounter"},
                {"name": "add_charge",        "description": "Add a procedure charge or line item to an encounter"},
                {"name": "generate_invoice",  "description": "Generate/create/finalize an invoice for an encounter"},
                {"name": "submit_claim",      "description": "Submit/file an insurance claim for an encounter"},
                {"name": "post_payment",      "description": "Post/record a payment received against a claim. Extract payer_type as 'patient' if the person/patient is paying, or 'insurance' if the insurer is paying. Extract transaction_type as 'adjustment' if it is an adjustment, otherwise 'payment'."},
                {"name": "view_claims",       "description": "Show/list/check status of insurance claims"},
                {"name": "insurance",         "description": "Add or view insurance policy/coverage for a patient"},
                {"name": "verify_eligibility","description": "Verify/check insurance eligibility for a patient"},
                {"name": "prior_auth",        "description": "Initiate/check/update prior authorization (PA) for a CPT code"},
                {"name": "update_claim_status","description": "Update/transition claim status (approve, deny, appeal, close)"},
                {"name": "record_denial",     "description": "Record a claim denial with a denial reason code"},
                {"name": "generate_eob",      "description": "Generate EOB/Explanation of Benefits or Remittance Advice for a claim"},
                {"name": "generate_bill",     "description": "Generate/create a downloadable patient bill or billing statement showing all charges, insurance payments, and remaining balance due"},
            ],
            rbac_rules=[
                {"intent": "view",              "allowed_roles": list(CAN_VIEW)},
                {"intent": "add_charge",        "allowed_roles": list(CAN_CHARGE)},
                {"intent": "generate_invoice",  "allowed_roles": list(CAN_INVOICE)},
                {"intent": "submit_claim",      "allowed_roles": list(CAN_INVOICE)},
                {"intent": "post_payment",      "allowed_roles": list(CAN_PAYMENT)},
                {"intent": "view_claims",       "allowed_roles": list(CAN_VIEW)},
                {"intent": "insurance",         "allowed_roles": list(CAN_VIEW)},
                {"intent": "verify_eligibility","allowed_roles": list(CAN_VIEW)},
                {"intent": "prior_auth",        "allowed_roles": list(CAN_PA)},
                {"intent": "update_claim_status","allowed_roles": list(CAN_INVOICE)},
                {"intent": "record_denial",     "allowed_roles": list(CAN_DENIAL)},
                {"intent": "generate_eob",      "allowed_roles": list(CAN_FORMS)},
                {"intent": "generate_bill",     "allowed_roles": list(CAN_FORMS)},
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
            context["action"] = action   # carry raw text for payer detection
            return self._handle_post_payment(entities, context, user_id)
        if intent == "view_claims":
            return self._handle_claims_view(entities, context, user_role)
        if intent == "insurance":
            return self._handle_insurance(entities, context, user_role, user_id)
        if intent == "verify_eligibility":
            return self._handle_verify_eligibility(entities, context)
        if intent == "prior_auth":
            return self._handle_prior_auth(entities, context, user_id)
        if intent == "update_claim_status":
            return self._handle_update_claim_status(entities, context, user_id)
        if intent == "record_denial":
            return self._handle_record_denial(entities, context, user_id)
        if intent == "generate_eob":
            return self._handle_generate_eob(entities, context)
        if intent == "generate_bill":
            return self._handle_generate_bill(entities, context, user_id)

        return self._success(
            {"hint": "Try: 'show billing for ENC-...', 'verify eligibility for P-...', 'generate invoice', 'submit claim', 'post payment', 'initiate PA'"},
            "Billing Agent ready. I manage charges, invoices, claims, payments, prior auth, and denials.",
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

            # ── Notify billing staff: DB row (Realtime) + email ──────────
            try:
                from app.services.notification_service import (
                    get_all_staff, send_billing_notification_email, notify_department,
                )
                billing_staff = get_all_staff(roles=["billing_staff", "billing_admin", "admin"])
                billing_emails = [
                    s.get("contact_email") or s.get("email")
                    for s in billing_staff
                    if s.get("contact_email") or s.get("email")
                ]
                if billing_emails:
                    send_billing_notification_email(
                        invoice_id   = invoice.get("invoice_id", enc_id),
                        encounter_id = enc_id,
                        patient_id   = invoice.get("patient_id", "N/A"),
                        total_amount = float(invoice.get("total_amount", 0)),
                        recipient_emails = billing_emails,
                    )
                # Save DB notification rows for in-app delivery (billing + finance depts)
                inv_id = invoice.get("invoice_id", enc_id)
                for dept in ["billing", "finance"]:
                    notify_department(
                        department=dept,
                        title=f"New Invoice Generated - {inv_id}",
                        description=(
                            f"Invoice {inv_id} generated for encounter {enc_id}. "
                            f"Total: ${float(invoice.get('total_amount', 0)):.2f}. "
                            f"Log in to review and process."
                        ),
                        severity="medium",
                        category="billing",
                        source_event_id_prefix=f"INV:{inv_id}",
                    )
            except Exception as notif_err:
                logger.warning("[BillingAgent] billing notification failed (non-fatal): %s", notif_err)

            return self._success(
                invoice,
                f"Invoice generated!\n"
                f"  Invoice ID   : {invoice['invoice_id']}\n"
                f"  Patient      : {invoice['patient_id']}\n"
                f"  Total Amount : ${float(invoice['total_amount']):.2f}\n"
                f"  Insurance    : {invoice.get('insurance_provider') or 'Self-pay'}\n"
                f"  Status       : PENDING\n"
                f"  📧 Billing staff notified."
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

        # Payer detection: check structured entity first (LLM may extract it),
        # then fall back to scanning the raw action string and free_text.
        raw_action = (context.get("action") or "").lower()
        free_text  = (entities.get("free_text") or context.get("free_text") or "").lower()
        scan_text  = " ".join([raw_action, free_text])

        explicit_payer = (entities.get("payer_type") or context.get("payer_type") or "").lower()
        if explicit_payer in ("patient", "insurance"):
            payer_type = explicit_payer
        elif "patient" in scan_text:
            payer_type = "patient"
        else:
            payer_type = "insurance"

        # Adjustment detection
        explicit_txn = (entities.get("transaction_type") or context.get("transaction_type") or "").lower()
        if explicit_txn in ("adjustment", "payment"):
            txn_type = explicit_txn
        elif "adjust" in scan_text:
            txn_type = "adjustment"
        else:
            txn_type = "payment"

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
        pid = entities.get("patient_id") or context.get("patient_id")

        # LLM may put the full action text in free_text, or it may be empty
        # Also check raw_action passed through context as fallback
        free_text = (
            entities.get("free_text") or
            context.get("action") or
            context.get("raw_action") or
            ""
        ).lower()

        # Detect intent from entities keys — if provider/policy fields present → add
        has_add_fields = bool(
            entities.get("provider_name") or
            entities.get("policy_number") or
            context.get("provider_name") or
            context.get("policy_number")
        )
        is_view = (
            ("show" in free_text or "view" in free_text or "coverage" in free_text)
            and not has_add_fields
        ) or (not pid and not has_add_fields)
        is_add = has_add_fields or ("add" in free_text and not is_view)

        logger.debug(
            "[BillingAgent] _handle_insurance: pid=%s is_view=%s is_add=%s role=%s entities=%s",
            pid, is_view, is_add, user_role, entities
        )

        if is_view:
            if not pid:
                return self._error("Please specify a patient ID.")
            summary = svc.format_coverage_summary(pid)
            return self._success({"patient_id": pid, "policies": svc.get_active_policies(pid)}, summary)

        if is_add:
            # RBAC already enforced by parse_agent_action at the top of handle()
            # LLM places parsed values in entities; context is a fallback
            provider  = (entities.get("provider_name") or context.get("provider_name", "")).strip()
            policy_no = (entities.get("policy_number") or context.get("policy_number", "")).strip()
            pol_type  = entities.get("policy_type") or entities.get("type") or context.get("type", "primary")
            plan_name = entities.get("plan_name") or context.get("plan_name", "")
            copay_val = float(entities.get("copay") or context.get("copay", 0))

            if not pid:
                return self._error("Please specify a patient ID to add insurance for.")
            if not provider:
                return self._error(
                    "Please specify the insurance provider name.\n"
                    "Example: 'Add insurance for patient P-1002. Provider is Aetna, policy number is AET-123456.'"
                )
            if not policy_no:
                return self._error(
                    "Please specify a policy number.\n"
                    "Example: 'Add insurance for patient P-1002. Provider is Aetna, policy number is AET-123456.'"
                )
            try:
                policy = svc.add_policy(
                    patient_id    = pid,
                    provider_name = provider,
                    policy_number = policy_no,
                    policy_type   = pol_type,
                    plan_name     = plan_name,
                    copay         = copay_val,
                    created_by    = user_id,
                )
                return self._success(
                    policy,
                    f"Insurance policy added for patient {pid}:\n"
                    f"  Policy ID : {policy['policy_id']}\n"
                    f"  Provider  : {provider}\n"
                    f"  Type      : {pol_type.title()}\n"
                    f"  Policy #  : {policy_no}"
                )
            except Exception as e:
                return self._error(f"Failed to add insurance: {e}")

        return self._error(
            "Please specify 'show insurance for P-XXXX' or use:\n"
            "'Add insurance for patient P-XXXX. Provider is [Name], policy number is [Number], type is primary.'"
        )
    # ── Eligibility Verification ──────────────────────────────────────────────

    def _handle_verify_eligibility(self, entities: dict, context: dict) -> dict:
        pid = entities.get("patient_id") or context.get("patient_id")
        if not pid:
            return self._error("Please specify a patient ID to verify eligibility.")
        try:
            from app.services.insurance_service import InsuranceService
            svc = InsuranceService()
            result = svc.verify_eligibility(pid)
            if not result["eligible"]:
                return self._success(result, f"Insurance eligibility check for {pid}:\n  Status: NOT ELIGIBLE\n  Reason: {result['reason']}")
            policies = result.get("policies", [])
            msg = f"Insurance eligibility verified for {pid}:\n  Status: ELIGIBLE\n"
            for p in policies:
                msg += (f"  {p['type'].title()}: {p['provider']} ({p['coverage_type']})\n"
                        f"    Copay: ${p['copay']:.2f} | Deductible remaining: ${p['deductible_remaining']:.2f}\n"
                        f"    Coinsurance: {p['coinsurance_pct']}% | OOP remaining: ${p.get('oop_remaining', 0):.2f}\n")
            return self._success(result, msg)
        except Exception as e:
            return self._error(f"Eligibility check failed: {e}")

    # ── Prior Authorization ───────────────────────────────────────────────────

    def _handle_prior_auth(self, entities: dict, context: dict, user_id: str) -> dict:
        from app.services.prior_auth_service import PriorAuthService
        svc = PriorAuthService()

        free_text = (entities.get("free_text") or "").lower()
        auth_id = context.get("auth_id") or entities.get("admission_id")  # PA- IDs parsed as admission_id
        enc_id = entities.get("encounter_id") or context.get("encounter_id")
        pid = entities.get("patient_id") or context.get("patient_id")

        # Check/view PA
        if any(w in free_text for w in ["check", "view", "show", "status", "list"]):
            if enc_id:
                pas = svc.get_pa_for_encounter(enc_id)
                if not pas:
                    return self._success({"pas": []}, f"No prior authorizations found for encounter {enc_id}.")
                msg = f"Prior authorizations for {enc_id} ({len(pas)}):\n"
                for pa in pas:
                    msg += f"  • {pa['auth_id']} | CPT: {pa['cpt_code']} | Status: {pa['status']}\n"
                return self._success({"pas": pas}, msg)
            # Show all pending
            pas = svc.get_pending_pas()
            msg = f"Pending PA requests ({len(pas)}):\n"
            for pa in pas[:10]:
                msg += f"  • {pa['auth_id']} | Patient: {pa['patient_id']} | CPT: {pa['cpt_code']}\n"
            return self._success({"pas": pas}, msg)

        # Initiate new PA
        code = entities.get("code") or context.get("cpt_code", "")
        icd10 = context.get("icd10_code", "")
        pol_id = entities.get("policy_id") or context.get("policy_id", "")

        if not enc_id or not code:
            return self._error("To initiate PA, provide: encounter ID, CPT code, and ICD-10 code.\n  Example: 'initiate PA for ENC-XXXX, CPT 27447, ICD-10 M17.11'")

        # Auto-find patient and policy if not provided
        if not pid and enc_id:
            try:
                from app.services.supabase_client import get_supabase
                sb = get_supabase()
                res = sb.table("encounters").select("patient_id").eq("encounter_id", enc_id).execute()
                if res.data:
                    pid = res.data[0]["patient_id"]
            except Exception:
                pass
        if not pol_id and pid:
            try:
                from app.services.insurance_service import InsuranceService
                policy = InsuranceService().get_primary_policy(pid)
                if policy:
                    pol_id = policy["policy_id"]
            except Exception:
                pass

        if not pid:
            return self._error("Could not determine patient for this encounter.")
        if not pol_id:
            return self._error("No insurance policy found. Please add insurance first.")
        if not icd10:
            icd10 = "UNSPECIFIED"

        try:
            pa = svc.initiate_pa(
                patient_id=pid, encounter_id=enc_id, policy_id=pol_id,
                cpt_code=code, icd10_code=icd10, requested_by=user_id,
            )
            requires = svc.check_pa_required(code)
            msg = (f"Prior Authorization initiated:\n"
                   f"  PA ID     : {pa['auth_id']}\n"
                   f"  CPT Code  : {code} {'(PA REQUIRED)' if requires else '(PA optional)'}\n"
                   f"  ICD-10    : {icd10}\n"
                   f"  Patient   : {pid}\n"
                   f"  Status    : PENDING")
            return self._success(pa, msg)
        except Exception as e:
            return self._error(f"Failed to initiate PA: {e}")

    # ── Claim Status Update ───────────────────────────────────────────────────

    def _handle_update_claim_status(self, entities: dict, context: dict, user_id: str) -> dict:
        clm_id = entities.get("claim_id") or context.get("claim_id")
        if not clm_id:
            return self._error("Please specify the claim ID.")
        free_text = (entities.get("free_text") or "").lower()
        status_map = {"approve": "approved", "deny": "denied", "appeal": "appealed",
                      "close": "closed", "submit": "submitted", "review": "in_review"}
        new_status = None
        for keyword, status in status_map.items():
            if keyword in free_text:
                new_status = status
                break
        if not new_status:
            new_status = context.get("new_status", "")
        if not new_status:
            return self._error("Please specify the new status: approve, deny, appeal, close, submit, or review.")
        try:
            from app.services.billing_service import BillingService
            result = BillingService().update_claim_status(clm_id, new_status, changed_by=user_id, notes=free_text)
            return self._success(result,
                f"Claim {clm_id} status updated:\n"
                f"  {result['old_status'].upper()} → {result['new_status'].upper()}")
        except ValueError as e:
            return self._error(str(e))

    # ── Record Denial ─────────────────────────────────────────────────────────

    def _handle_record_denial(self, entities: dict, context: dict, user_id: str) -> dict:
        clm_id = entities.get("claim_id") or context.get("claim_id")
        if not clm_id:
            return self._error("Please specify the claim ID.")
        code = entities.get("code") or context.get("denial_code", "")
        if not code:
            return self._error("Please specify the denial code (e.g. CO-45, PR-1, OA-23).")
        try:
            from app.services.denial_service import DenialService
            svc = DenialService()
            denial = svc.record_denial(clm_id, code, created_by=user_id)
            corrective = svc.suggest_corrective_action(code)
            return self._success(denial,
                f"Denial recorded for claim {clm_id}:\n"
                f"  Denial ID : {denial['denial_id']}\n"
                f"  Code      : {code}\n"
                f"  Reason    : {denial.get('denial_reason', 'N/A')}\n"
                f"  Action    : {corrective}")
        except (ValueError, RuntimeError) as e:
            return self._error(str(e))

    # ── EOB Generation ────────────────────────────────────────────────────────

    def _handle_generate_eob(self, entities: dict, context: dict) -> dict:
        clm_id = entities.get("claim_id") or context.get("claim_id")
        if not clm_id:
            return self._error("Please specify the claim ID for EOB generation.")
        try:
            from app.services.billing_service import BillingService
            eob = BillingService().generate_eob_data(clm_id)
            claim = eob["claim"]
            patient = eob.get("patient", {})
            msg = (f"EOB / Remittance Advice for {clm_id}:\n"
                   f"  Patient     : {patient.get('full_name', 'N/A')}\n"
                   f"  Total Charge: ${float(claim.get('total_charge', 0)):.2f}\n"
                   f"  Paid        : ${float(claim.get('total_paid', 0)):.2f}\n"
                   f"  Adjusted    : ${float(claim.get('total_adjusted', 0)):.2f}\n"
                   f"  Status      : {claim.get('status', 'N/A').upper()}\n"
                   f"  Line Items  : {len(eob.get('line_items', []))}\n"
                   f"  Transactions: {len(eob.get('transactions', []))}")
            if eob.get("denials"):
                msg += f"\n  Denials     : {len(eob['denials'])}"
            return self._success(eob, msg)
        except (ValueError, RuntimeError) as e:
            return self._error(str(e))

    # ── Generate Patient Bill ─────────────────────────────────────────────────

    def _handle_generate_bill(self, entities: dict, context: dict, user_id: str) -> dict:
        pid = entities.get("patient_id") or context.get("patient_id")
        if not pid:
            return self._error("Please specify a patient ID.\nExample: 'Generate bill for patient P-1004'")

        try:
            from app.services.supabase_client import get_supabase
            from app.config import settings

            sb = get_supabase()

            # Validate patient exists
            pat_res = (
                sb.table("patients")
                .select("patient_id, full_name")
                .eq("patient_id", pid)
                .execute()
            )
            if not pat_res.data:
                return self._error(f"Patient {pid} not found in the system.")
            patient_name = pat_res.data[0].get("full_name", pid)

            # Pull claim data for the chat summary
            claims_res = (
                sb.table("claims")
                .select("claim_id, total_charge, total_paid, total_adjusted, balance, status")
                .eq("patient_id", pid)
                .execute()
            )
            claims = claims_res.data or []

            grand_charge   = sum(float(c.get("total_charge",   0) or 0) for c in claims)
            grand_paid     = sum(float(c.get("total_paid",     0) or 0) for c in claims)
            grand_adjusted = sum(float(c.get("total_adjusted", 0) or 0) for c in claims)
            amount_due     = max(0, grand_charge - grand_paid - grand_adjusted)

            # Full backend URL so the link works when opened from the frontend
            backend_url  = getattr(settings, "backend_url", "http://localhost:8000")
            download_url = f"{backend_url}/api/billing/forms/bill/{pid}/pdf"

            # Build per-claim breakdown for chat
            claim_lines = ""
            for c in claims[:5]:
                bal = float(c.get("balance") or (
                    float(c.get("total_charge", 0) or 0)
                    - float(c.get("total_paid", 0) or 0)
                    - float(c.get("total_adjusted", 0) or 0)
                ))
                claim_lines += (
                    f"  • {c.get('claim_id', 'N/A')} | "
                    f"Status: {c.get('status', 'unknown').upper()} | "
                    f"Charged: ${float(c.get('total_charge', 0) or 0):,.2f} | "
                    f"Paid: ${float(c.get('total_paid', 0) or 0):,.2f} | "
                    f"Balance: ${max(0, bal):,.2f}\n"
                )

            _sep = "\u2500" * 29
            msg = (
                f"\u2705 Bill ready for {patient_name} ({pid})\n\n"
                f"  Total Charges   : ${grand_charge:,.2f}\n"
                f"  Insurance Paid  : ${grand_paid:,.2f}\n"
                f"  Adjustments     : ${grand_adjusted:,.2f}\n"
                f"  {_sep}\n"
                f"  AMOUNT DUE      : ${amount_due:,.2f}\n"
            )
            if claim_lines:
                msg += f"\nClaim Breakdown:\n{claim_lines}"
            msg += f"\n[\U0001f4c4 Download Bill (PDF)]({download_url})"

            return self._success(
                {
                    "patient_id":     pid,
                    "patient_name":   patient_name,
                    "download_url":   download_url,
                    "total_charges":  grand_charge,
                    "insurance_paid": grand_paid,
                    "amount_due":     amount_due,
                    "claim_count":    len(claims),
                },
                msg,
            )

        except (ValueError, RuntimeError) as e:
            return self._error(str(e))
        except Exception as e:
            logger.error("[BillingAgent] generate_bill failed for %s: %s", pid, e)
            return self._error(f"Could not generate bill for patient {pid}: {e}")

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
