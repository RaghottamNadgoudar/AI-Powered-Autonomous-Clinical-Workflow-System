"""
Agent Dispatcher — selects and coordinates departmental agents.
Sits between the Orchestrator and the agent layer. Maintains the
registry of active agents and routes tasks to the right department.

Architecture (from system design):
  Main Orchestrator → Agent Dispatcher → [ICU|ER|Surgery|...] Agent
"""

from typing import Optional
import logging

logger = logging.getLogger(__name__)

# Registry: department name → agent instance
_AGENT_REGISTRY: dict[str, object] = {}


def register_agent(department: str, agent) -> None:
    """Register a departmental agent so the dispatcher can find it."""
    _AGENT_REGISTRY[department.lower()] = agent
    logger.info(f"Agent registered for department: {department}")


def get_agent(department: str):
    """Retrieve a registered agent by department name."""
    return _AGENT_REGISTRY.get(department.lower())


def list_registered_agents() -> list[str]:
    """Return names of all currently registered departments."""
    return list(_AGENT_REGISTRY.keys())


def dispatch(department: str, task: dict) -> Optional[dict]:
    """
    Dispatch a task to the appropriate departmental agent.

    Args:
        department: Target department (e.g. 'icu', 'pharmacy').
        task: Task payload with action and context.

    Returns:
        Agent response dict, or None if no agent found.
    """
    agent = get_agent(department)
    if not agent:
        logger.warning(f"No agent registered for department: {department}")
        return {
            "error": f"No agent available for department '{department}'",
            "registered_departments": list_registered_agents(),
        }

    return agent.handle(task)
