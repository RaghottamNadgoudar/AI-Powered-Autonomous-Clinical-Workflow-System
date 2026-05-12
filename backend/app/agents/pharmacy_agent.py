"""
Pharmacy Agent — handles WRITE operations only.

  ✅ order / dispense medication (updates stock in Supabase)
  ✅ drug-drug interaction checks
  ✅ reorder alert generation

  ❌ NOT for data retrieval — all read queries (availability, stock levels,
     drug lists, prices) are routed to QueryAgent which reads the `pharmacy`
     table directly via SQL.  No hardcoded inventory in this file.
"""

import logging
from datetime import datetime, timezone
from app.agents.base_agent import BaseAgent

logger = logging.getLogger(__name__)

# Drug-drug interaction rules (clinical safety, kept here — not a DB concern)
_INTERACTIONS: list[tuple] = [
    ("warfarin",  "aspirin",    "HIGH",   "Increased bleeding risk"),
    ("warfarin",  "ibuprofen",  "HIGH",   "Increased bleeding / GI risk"),
    ("morphine",  "diazepam",   "HIGH",   "Respiratory depression risk"),
    ("fentanyl",  "diazepam",   "HIGH",   "Severe respiratory depression"),
    ("fentanyl",  "midazolam",  "HIGH",   "Severe respiratory depression"),
    ("metformin", "contrast",   "MEDIUM", "Risk of lactic acidosis"),
    ("heparin",   "aspirin",    "MEDIUM", "Additive anticoagulation"),
    ("ssri",      "tramadol",   "HIGH",   "Serotonin syndrome risk"),
]


def _get_supabase():
    from app.services.supabase_client import get_supabase
    return get_supabase()


class PharmacyAgent(BaseAgent):
    def __init__(self):
        super().__init__(department="pharmacy", name="Pharmacy Operations Agent")

    # ── Router ────────────────────────────────────────────────────────────────

    def handle(self, task: dict) -> dict:
        action  = task.get("action", "").lower()
        context = task.get("context", {})

        # Drug-drug interaction check
        if any(k in action for k in ["interact", "check drug", "drug-drug", "drug interaction"]):
            return self._check_interaction(context)

        # Dispense / order (WRITE)
        if any(k in action for k in ["order", "dispense", "fulfil", "fill prescription"]):
            return self._dispense_order(context)

        # Reorder alert generation
        if any(k in action for k in ["reorder", "low stock alert", "stock alert"]):
            return self._check_reorder_alerts()

        # Anything else (inventory read, availability, list) should have gone
        # to QueryAgent.  Return a clear redirect message so the orchestrator
        # knows to re-route.
        return self._error(
            "Pharmacy agent only handles orders, dispenses, and interaction checks. "
            "For drug availability or inventory queries please use the Query agent."
        )

    # ── Dispense order ────────────────────────────────────────────────────────

    def _dispense_order(self, context: dict) -> dict:
        drug_name  = (context.get("drug") or context.get("drug_name") or "").strip()
        qty        = int(context.get("quantity", 1))
        patient_id = context.get("patient_id", "unknown")

        if not drug_name:
            return self._error("Provide 'drug' (name or generic name) in context.")

        try:
            sb = _get_supabase()
            # Search by drug_name or generic_name (case-insensitive)
            res = (
                sb.table("pharmacy")
                .select("drug_id, drug_name, generic_name, quantity_in_stock, unit, is_available")
                .or_(f"drug_name.ilike.%{drug_name}%,generic_name.ilike.%{drug_name}%")
                .limit(1)
                .execute()
            )
            rows = res.data or []
            if not rows:
                return self._error(f"Drug '{drug_name}' not found in formulary.")

            row = rows[0]
            if not row.get("is_available", False):
                return self._error(f"Drug '{row['drug_name']}' is marked unavailable.")

            stock = row.get("quantity_in_stock", 0)
            if stock < qty:
                return self._alert(
                    {"drug": row["drug_name"], "requested": qty, "available": stock},
                    [f"Insufficient stock: only {stock} {row['unit']} of {row['drug_name']} in stock."],
                    "Order cannot be fulfilled",
                )

            # Deduct stock
            new_stock = stock - qty
            sb.table("pharmacy").update({"quantity_in_stock": new_stock}).eq("drug_id", row["drug_id"]).execute()

            return self._success(
                {
                    "drug":              row["drug_name"],
                    "quantity_dispensed": qty,
                    "remaining_stock":   new_stock,
                    "unit":              row["unit"],
                    "patient_id":        patient_id,
                    "dispensed_at":      datetime.now(timezone.utc).isoformat(),
                },
                f"✅ Dispensed {qty} {row['unit']} of {row['drug_name']} to {patient_id}. "
                f"Remaining stock: {new_stock} {row['unit']}.",
            )
        except Exception as e:
            logger.error("[PharmacyAgent] Dispense failed: %s", e)
            return self._error(f"Failed to process dispensing order: {e}")

    # ── Drug interaction check ────────────────────────────────────────────────

    def _check_interaction(self, context: dict) -> dict:
        drugs = [d.lower().strip() for d in context.get("drugs", [])]
        if len(drugs) < 2:
            return self._error("Provide at least 2 drugs in context['drugs'] list.")

        found = []
        for d1, d2, severity, reason in _INTERACTIONS:
            if d1 in drugs and d2 in drugs:
                found.append({"drug_1": d1, "drug_2": d2, "severity": severity, "reason": reason})

        if found:
            alerts = [
                f"{i['severity']} interaction: {i['drug_1']} + {i['drug_2']} — {i['reason']}"
                for i in found
            ]
            return self._alert({"interactions": found}, alerts, "⚠️ Drug interaction detected")

        return self._success(
            {"interactions": [], "drugs_checked": drugs},
            f"No known interactions found between: {', '.join(drugs)}.",
        )

    # ── Reorder alerts ────────────────────────────────────────────────────────

    def _check_reorder_alerts(self) -> dict:
        try:
            sb = _get_supabase()
            # Fetch all drugs where stock <= reorder_level
            res = sb.table("pharmacy").select(
                "drug_name, generic_name, quantity_in_stock, reorder_level, unit"
            ).execute()
            all_drugs = res.data or []
            low = [
                r for r in all_drugs
                if r.get("quantity_in_stock", 0) <= r.get("reorder_level", 0)
            ]
            if low:
                alerts = [
                    f"Reorder needed: {r['drug_name']} — {r['quantity_in_stock']} {r['unit']} "
                    f"(reorder at {r['reorder_level']})"
                    for r in low
                ]
                return self._alert({"low_stock": low, "count": len(low)}, alerts, "⚠️ Reorder alerts")
            return self._success({"low_stock": [], "count": 0}, "✅ All stock levels are adequate.")
        except Exception as e:
            logger.error("[PharmacyAgent] Reorder check failed: %s", e)
            return self._error(f"Could not check reorder alerts: {e}")


pharmacy_agent = PharmacyAgent()
