"""
Base Agent — abstract interface that all departmental agents implement.

Every agent in the system follows this contract:
  - handle(task) → processes a task and returns structured result
  - get_status()  → returns agent health and current load
  - department    → string identifier for dispatcher routing

From system design:
  Each module is an independently deployable microservice with its
  own database schema, API contract, and agent.
"""

from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Optional


class BaseAgent(ABC):
    """
    Abstract base class for all hospital departmental agents.
    
    Agents are the action layer — they receive decomposed tasks from the
    orchestrator and execute concrete clinical or administrative operations.
    """

    def __init__(self, department: str, name: str):
        self.department = department
        self.name = name
        self.started_at = datetime.now(timezone.utc).isoformat()
        self._tasks_handled = 0

    @abstractmethod
    def handle(self, task: dict) -> dict:
        """
        Process a task dispatched by the orchestrator.
        
        Args:
            task: {
                "action": str,           # What to do
                "priority": str,         # low|medium|high|critical
                "context": dict,         # Additional parameters
                "user_role": str,        # Who requested this
                "requires_escalation": bool,
            }
        
        Returns:
            dict with "status", "result", and optional "alerts"
        """
        pass

    def get_status(self) -> dict:
        """Return agent health and operational status."""
        return {
            "department": self.department,
            "name": self.name,
            "status": "operational",
            "tasks_handled": self._tasks_handled,
            "started_at": self.started_at,
        }

    def _success(self, result: dict, message: str = "Task completed") -> dict:
        """Standard success response format."""
        self._tasks_handled += 1
        return {
            "status": "success",
            "department": self.department,
            "message": message,
            "result": result,
            "alerts": [],
        }

    def _alert(self, result: dict, alerts: list[str], message: str = "Task completed with alerts") -> dict:
        """Response with alerts (escalation warnings)."""
        self._tasks_handled += 1
        return {
            "status": "alert",
            "department": self.department,
            "message": message,
            "result": result,
            "alerts": alerts,
        }

    def _error(self, message: str, details: Optional[dict] = None) -> dict:
        """Standard error response format."""
        return {
            "status": "error",
            "department": self.department,
            "message": message,
            "result": details or {},
            "alerts": [],
        }
