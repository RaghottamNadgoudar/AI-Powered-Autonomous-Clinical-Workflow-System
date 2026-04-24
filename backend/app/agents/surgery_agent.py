"""
Surgery Agent — OR scheduling, surgical checklist automation,
equipment readiness, and team coordination.
"""

import uuid
import logging
from datetime import datetime, timezone, timedelta
from app.agents.base_agent import BaseAgent

logger = logging.getLogger(__name__)

# Mock OR schedule
_OR_SCHEDULE: list[dict] = []

# Mock equipment
_EQUIPMENT: dict[str, dict] = {
    "OR-1": {"status": "available", "next_available": None},
    "OR-2": {"status": "occupied",  "next_available": (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()},
    "OR-3": {"status": "available", "next_available": None},
    "OR-4": {"status": "maintenance", "next_available": (datetime.now(timezone.utc) + timedelta(hours=6)).isoformat()},
}


class SurgeryAgent(BaseAgent):
    def __init__(self):
        super().__init__(department="surgery", name="Surgery Scheduling Agent")

    def handle(self, task: dict) -> dict:
        action = task.get("action", "").lower()
        context = task.get("context", {})

        if any(k in action for k in ["schedule", "book", "request surgery"]):
            return self._schedule_surgery(context)
        elif any(k in action for k in ["checklist", "prep", "pre-op"]):
            return self._generate_checklist(context)
        elif any(k in action for k in ["or status", "operating room", "availability"]):
            return self._get_or_status()
        elif any(k in action for k in ["cancel", "reschedule"]):
            return self._cancel_surgery(context)
        else:
            return self._get_or_status()

    def _get_or_status(self) -> dict:
        available = [k for k, v in _EQUIPMENT.items() if v["status"] == "available"]
        alerts = []
        if not available:
            alerts.append("WARNING: No operating rooms currently available.")
        return self._success(
            {
                "operating_rooms": _EQUIPMENT,
                "available_count": len(available),
                "scheduled_surgeries": len(_OR_SCHEDULE),
                "timestamp": datetime.now(timezone.utc).isoformat(),
            },
            "OR status retrieved",
        ) if not alerts else self._alert(
            {"operating_rooms": _EQUIPMENT, "available_count": 0},
            alerts, "No ORs available"
        )

    def _schedule_surgery(self, context: dict) -> dict:
        available_ors = [k for k, v in _EQUIPMENT.items() if v["status"] == "available"]
        if not available_ors:
            return self._alert(
                {"available_ors": 0},
                ["No operating rooms available. Surgery cannot be scheduled immediately."],
                "Surgery scheduling failed",
            )

        surgery_id = f"SRG-{uuid.uuid4().hex[:6].upper()}"
        or_room = available_ors[0]
        scheduled_time = context.get(
            "scheduled_time",
            (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        )

        entry = {
            "surgery_id": surgery_id,
            "patient_id": context.get("patient_id", "unknown"),
            "surgeon": context.get("surgeon", "unassigned"),
            "procedure": context.get("procedure", "unspecified"),
            "or_room": or_room,
            "scheduled_time": scheduled_time,
            "status": "scheduled",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        _OR_SCHEDULE.append(entry)
        _EQUIPMENT[or_room]["status"] = "reserved"

        return self._success(entry, f"Surgery {surgery_id} scheduled in {or_room}")

    def _generate_checklist(self, context: dict) -> dict:
        procedure = context.get("procedure", "general surgery")
        checklist = [
            "Patient identity verified (name + DOB + MRN)",
            "Informed consent signed and filed",
            "Allergies reviewed and documented",
            "Pre-op labs reviewed (CBC, BMP, coagulation)",
            "Anesthesia team briefed",
            "Blood bank notified (type & screen)",
            "Surgical site marked by surgeon",
            "Equipment sterilization confirmed",
            "Implants/prosthetics available if required",
            "Post-op ICU/ward bed reserved",
            f"Procedure-specific prep for: {procedure}",
        ]
        return self._success(
            {"procedure": procedure, "checklist": checklist, "items": len(checklist)},
            f"Pre-op checklist generated for {procedure}",
        )

    def _cancel_surgery(self, context: dict) -> dict:
        surgery_id = context.get("surgery_id")
        for entry in _OR_SCHEDULE:
            if entry["surgery_id"] == surgery_id:
                entry["status"] = "cancelled"
                _EQUIPMENT[entry["or_room"]]["status"] = "available"
                return self._success({"surgery_id": surgery_id}, f"Surgery {surgery_id} cancelled.")
        return self._error(f"Surgery {surgery_id} not found.")


surgery_agent = SurgeryAgent()
