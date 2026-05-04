"""
ICU Agent — manages Intensive Care Unit operations.

Responsibilities from system design (Module 2 — Clinical Operations):
  - Bed management and allocation
  - Ventilator allocation and monitoring
  - Escalation alerts (ICU utilization > 85% → triggers DeepSeek-R1)
  - Patient acuity scoring
  - Transfer candidate identification

Key automation flow (from system design §8.4):
  Every 15 minutes → KPI Engine recomputes bed.utilization[]
  If ICU utilization > 85% → Reasoning LLM activated
  Agent evaluates: patient acuity, discharge predictions, transfer candidates
  Action plan → CMO notified → Auto-execute approved actions
"""

import random
from datetime import datetime, timezone
from typing import Optional

from app.agents.base_agent import BaseAgent

# ── Mock ICU Data Store (replaced by Supabase in Phase 2) ─────────────────────

ICU_BEDS: list[dict] = [
    {"id": f"ICU-{i:02d}", "status": random.choice(["occupied", "occupied", "occupied", "available", "maintenance"]),
     "patient_id": f"PT-{random.randint(1000,9999)}" if random.random() > 0.3 else None,
     "acuity_score": random.randint(3, 10) if random.random() > 0.3 else None,
     "hours_admitted": random.randint(2, 96) if random.random() > 0.3 else None}
    for i in range(1, 21)  # 20 ICU beds
]

VENTILATORS: list[dict] = [
    {"id": f"VENT-{i:02d}",
     "status": random.choice(["in_use", "in_use", "available", "maintenance"]),
     "patient_id": f"PT-{random.randint(1000,9999)}" if random.random() > 0.4 else None}
    for i in range(1, 11)  # 10 ventilators
]

# Escalation threshold from system design
ICU_ESCALATION_THRESHOLD = 0.85  # 85% occupancy


class ICUAgent(BaseAgent):
    """
    ICU Departmental Agent.
    
    Handles all ICU operational decisions: bed allocation, ventilator
    management, patient acuity assessment, and critical escalations.
    When occupancy exceeds 85%, this agent flags for CMO notification
    and DeepSeek-R1 reasoning to determine optimal resource actions.
    """

    def __init__(self):
        super().__init__(department="icu", name="ICU Operations Agent")

    # ── Core handler ─────────────────────────────────────────────────────────

    def handle(self, task: dict) -> dict:
        """Route the task to the appropriate ICU operation."""
        action = task.get("action", "").lower()
        context = task.get("context", {})
        priority = task.get("priority", "medium")
        user_role = task.get("user_role", "").lower()  # Get user role for role-aware messaging

        # Action routing
        if any(kw in action for kw in ["bed", "admit", "allocate", "available"]):
            return self._handle_bed_management(context, priority, user_role)

        elif any(kw in action for kw in ["ventilator", "vent", "breathing", "intubat"]):
            return self._handle_ventilator(context, priority, user_role)

        elif any(kw in action for kw in ["status", "capacity", "occupancy", "overview", "how many", "count", "patients"]):
            return self._get_icu_status(user_role)

        elif any(kw in action for kw in ["escalat", "critical", "alert", "transfer"]):
            return self._handle_escalation(context, priority)

        elif any(kw in action for kw in ["acuity", "score", "patient risk"]):
            patient_id = context.get("patient_id")
            return self._get_patient_acuity(patient_id)

        else:
            # Default: return full ICU status
            return self._get_icu_status(user_role)

    # ── ICU Operations ────────────────────────────────────────────────────────

    def _get_icu_status(self, user_role: str = None) -> dict:
        """Return current ICU bed and ventilator utilization metrics with role-aware messaging."""
        occupied = sum(1 for b in ICU_BEDS if b["status"] == "occupied")
        available = sum(1 for b in ICU_BEDS if b["status"] == "available")
        maintenance = sum(1 for b in ICU_BEDS if b["status"] == "maintenance")
        total = len(ICU_BEDS)

        utilization = occupied / total if total > 0 else 0

        vents_in_use = sum(1 for v in VENTILATORS if v["status"] == "in_use")
        vents_available = sum(1 for v in VENTILATORS if v["status"] == "available")

        result = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "beds": {
                "total": total,
                "occupied": occupied,
                "available": available,
                "maintenance": maintenance,
                "utilization_pct": round(utilization * 100, 1),
            },
            "ventilators": {
                "total": len(VENTILATORS),
                "in_use": vents_in_use,
                "available": vents_available,
            },
            "critical_threshold_reached": utilization >= ICU_ESCALATION_THRESHOLD,
        }

        alerts = []
        if utilization >= ICU_ESCALATION_THRESHOLD:
            alerts.append(
                f"CRITICAL: ICU occupancy at {round(utilization * 100, 1)}% "
                f"(threshold: {ICU_ESCALATION_THRESHOLD * 100}%). CMO notification required."
            )

        if vents_available == 0:
            alerts.append("WARNING: All ventilators are in use. Emergency procurement may be needed.")

        # Role-aware messaging
        if alerts:
            # Management roles get alert language with action items
            if user_role in ["cmo", "board", "dept_head"]:
                message = "ICU status retrieved — action required"
            else:
                # Clinical staff get simple, clear status
                message = f"ICU currently has {occupied} patients in {total} beds ({round(utilization * 100, 1)}% occupancy). {available} beds available."
            return self._alert(result, alerts, message)
        
        # No alerts - simple status message for everyone
        return self._success(result, f"ICU currently has {occupied} patients in {total} beds. {available} beds available.")

    def _handle_bed_management(self, context: dict, priority: str, user_role: str = None) -> dict:
        """Allocate or query ICU beds."""
        available_beds = [b for b in ICU_BEDS if b["status"] == "available"]

        if not available_beds:
            # Check if any patients can be transferred
            transfer_candidates = self._identify_transfer_candidates()
            return self._alert(
                result={
                    "available_beds": 0,
                    "transfer_candidates": transfer_candidates,
                    "action_required": "Consider transferring stable patients to step-down unit",
                },
                alerts=["No ICU beds available. Transfer candidates identified."],
                message="No ICU beds available",
            )

        # Allocate the first available bed
        bed = available_beds[0]
        patient_id = context.get("patient_id", f"PT-{datetime.now().strftime('%H%M%S')}")

        # Update mock store
        bed["status"] = "occupied"
        bed["patient_id"] = patient_id
        bed["hours_admitted"] = 0
        bed["acuity_score"] = context.get("acuity_score", 7)

        return self._success(
            result={
                "bed_assigned": bed["id"],
                "patient_id": patient_id,
                "remaining_available": len(available_beds) - 1,
            },
            message=f"Bed {bed['id']} allocated to patient {patient_id}",
        )

    def _handle_ventilator(self, context: dict, priority: str, user_role: str = None) -> dict:
        """Allocate or check ventilators."""
        available_vents = [v for v in VENTILATORS if v["status"] == "available"]

        if not available_vents:
            return self._alert(
                result={"available": 0, "total": len(VENTILATORS)},
                alerts=["No ventilators available. Emergency equipment procurement required."],
                message="No ventilators available",
            )

        vent = available_vents[0]
        patient_id = context.get("patient_id", f"PT-{datetime.now().strftime('%H%M%S')}")
        vent["status"] = "in_use"
        vent["patient_id"] = patient_id

        return self._success(
            result={
                "ventilator_assigned": vent["id"],
                "patient_id": patient_id,
                "remaining_available": len(available_vents) - 1,
            },
            message=f"Ventilator {vent['id']} assigned to patient {patient_id}",
        )

    def _handle_escalation(self, context: dict, priority: str) -> dict:
        """Handle escalation events — alerts CMO, logs for DeepSeek-R1 analysis."""
        status = self._get_icu_status()
        transfer_candidates = self._identify_transfer_candidates()

        escalation_data = {
            "triggered_at": datetime.now(timezone.utc).isoformat(),
            "trigger_priority": priority,
            "icu_snapshot": status["result"],
            "transfer_candidates": transfer_candidates,
            "recommended_actions": [
                "Notify CMO immediately",
                "Review stable patients for step-down transfer",
                "Alert Surgery team to pause elective procedures",
                "Activate overflow protocol for post-op patients",
            ],
        }

        alerts = [
            f"ESCALATION TRIGGERED: Priority {priority.upper()}",
            "CMO notification sent (simulated)",
            "Resource allocation optimization queued for DeepSeek-R1 analysis",
        ]

        return self._alert(escalation_data, alerts, "ICU escalation protocol activated")

    def _get_patient_acuity(self, patient_id: Optional[str]) -> dict:
        """Return acuity score for a specific patient or all patients."""
        if patient_id:
            for bed in ICU_BEDS:
                if bed.get("patient_id") == patient_id:
                    return self._success(
                        result={
                            "patient_id": patient_id,
                            "bed": bed["id"],
                            "acuity_score": bed.get("acuity_score"),
                            "hours_admitted": bed.get("hours_admitted"),
                            "risk_level": self._acuity_to_risk(bed.get("acuity_score", 5)),
                        },
                        message=f"Acuity data for {patient_id}",
                    )
            return self._error(f"Patient {patient_id} not found in ICU")

        # Return all patients sorted by acuity
        patients = [
            {
                "patient_id": b["patient_id"],
                "bed": b["id"],
                "acuity_score": b.get("acuity_score"),
                "risk_level": self._acuity_to_risk(b.get("acuity_score", 5)),
                "hours_admitted": b.get("hours_admitted"),
            }
            for b in ICU_BEDS if b.get("patient_id")
        ]
        patients.sort(key=lambda x: (x.get("acuity_score") or 0), reverse=True)

        return self._success(
            result={"patients": patients, "count": len(patients)},
            message="ICU patient acuity overview",
        )

    def _identify_transfer_candidates(self) -> list[dict]:
        """
        Identify patients with low acuity scores who could be transferred
        to a step-down unit to free up ICU capacity.
        """
        candidates = []
        for bed in ICU_BEDS:
            if (
                bed["status"] == "occupied"
                and bed.get("acuity_score") is not None
                and bed.get("acuity_score") <= 4  # Low acuity = potentially transferable
                and bed.get("hours_admitted", 0) >= 24  # Admitted >24 hrs
            ):
                candidates.append({
                    "patient_id": bed["patient_id"],
                    "bed": bed["id"],
                    "acuity_score": bed["acuity_score"],
                    "hours_admitted": bed["hours_admitted"],
                    "transfer_recommendation": "Step-down unit",
                })
        return candidates

    @staticmethod
    def _acuity_to_risk(score: Optional[int]) -> str:
        """Convert numeric acuity score to a risk label."""
        if score is None:
            return "unknown"
        if score >= 8:
            return "critical"
        elif score >= 6:
            return "high"
        elif score >= 4:
            return "medium"
        return "low"


# Singleton ICU agent — registered with dispatcher at startup
icu_agent = ICUAgent()
