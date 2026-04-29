"""
Pharmacy Agent — Medication inventory, prescription tracking,
drug interaction checks, and order validation.
"""

import logging
from datetime import datetime, timezone
from app.agents.base_agent import BaseAgent

logger = logging.getLogger(__name__)

# Mock inventory (replaced by Supabase in full production)
_INVENTORY: dict[str, dict] = {
    "paracetamol":   {"stock": 500, "unit": "tablets", "reorder_at": 100},
    "amoxicillin":   {"stock": 80,  "unit": "capsules", "reorder_at": 50},
    "morphine":      {"stock": 20,  "unit": "vials",    "reorder_at": 10},
    "insulin":       {"stock": 45,  "unit": "vials",    "reorder_at": 20},
    "heparin":       {"stock": 12,  "unit": "vials",    "reorder_at": 15},
    "metformin":     {"stock": 300, "unit": "tablets",  "reorder_at": 80},
}

# Simple drug interaction rules
_INTERACTIONS: list[tuple] = [
    ("warfarin", "aspirin",    "HIGH",   "Increased bleeding risk"),
    ("morphine", "diazepam",   "HIGH",   "Respiratory depression risk"),
    ("metformin","contrast",   "MEDIUM", "Risk of lactic acidosis"),
    ("heparin",  "aspirin",    "MEDIUM", "Additive anticoagulation"),
]


class PharmacyAgent(BaseAgent):
    def __init__(self):
        super().__init__(department="pharmacy", name="Pharmacy Operations Agent")

    def handle(self, task: dict) -> dict:
        action = task.get("action", "").lower()
        context = task.get("context", {})

        if any(k in action for k in ["inventory", "stock", "supply"]):
            return self._get_inventory()
        elif any(k in action for k in ["order", "prescri", "dispense", "medication"]):
            return self._process_order(context)
        elif any(k in action for k in ["interact", "check drug", "drug-drug"]):
            return self._check_interaction(context)
        elif any(k in action for k in ["reorder", "low stock", "alert"]):
            return self._check_reorder_alerts()
        else:
            return self._get_inventory()

    def _get_inventory(self) -> dict:
        low_stock = [
            {"drug": k, **v} for k, v in _INVENTORY.items()
            if v["stock"] <= v["reorder_at"]
        ]
        alerts = [f"LOW STOCK: {i['drug']} ({i['stock']} {i['unit']} remaining)" for i in low_stock]
        result = {
            "inventory": [{"drug": k, **v} for k, v in _INVENTORY.items()],
            "low_stock_count": len(low_stock),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        if alerts:
            return self._alert(result, alerts, "Pharmacy inventory — reorder required")
        return self._success(result, "Pharmacy inventory retrieved")

    def _process_order(self, context: dict) -> dict:
        drug = context.get("drug", "").lower()
        qty = int(context.get("quantity", 1))
        patient_id = context.get("patient_id", "unknown")

        if drug not in _INVENTORY:
            return self._error(f"Drug '{drug}' not found in formulary.")

        item = _INVENTORY[drug]
        if item["stock"] < qty:
            return self._alert(
                {"drug": drug, "requested": qty, "available": item["stock"]},
                [f"Insufficient stock for {drug}. Only {item['stock']} {item['unit']} available."],
                "Order cannot be fulfilled",
            )

        item["stock"] -= qty
        return self._success(
            {
                "drug": drug,
                "quantity_dispensed": qty,
                "remaining_stock": item["stock"],
                "patient_id": patient_id,
                "dispensed_at": datetime.now(timezone.utc).isoformat(),
            },
            f"Order fulfilled: {qty} {item['unit']} of {drug} dispensed to {patient_id}",
        )

    def _check_interaction(self, context: dict) -> dict:
        drugs = [d.lower().strip() for d in context.get("drugs", [])]
        if len(drugs) < 2:
            return self._error("Provide at least 2 drugs in context['drugs'] list.")

        found = []
        for d1, d2, severity, reason in _INTERACTIONS:
            if d1 in drugs and d2 in drugs:
                found.append({"drug_1": d1, "drug_2": d2, "severity": severity, "reason": reason})

        if found:
            alerts = [f"{i['severity']} interaction: {i['drug_1']} + {i['drug_2']} — {i['reason']}" for i in found]
            return self._alert({"interactions": found}, alerts, "Drug interaction detected")
        return self._success({"interactions": [], "drugs_checked": drugs}, "No interactions found")

    def _check_reorder_alerts(self) -> dict:
        low = [{"drug": k, **v} for k, v in _INVENTORY.items() if v["stock"] <= v["reorder_at"]]
        alerts = [f"Reorder needed: {i['drug']} ({i['stock']} left)" for i in low]
        if alerts:
            return self._alert({"low_stock": low}, alerts, "Reorder alerts")
        return self._success({"low_stock": []}, "All stock levels adequate")


pharmacy_agent = PharmacyAgent()
