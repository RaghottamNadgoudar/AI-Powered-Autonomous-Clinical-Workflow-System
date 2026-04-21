"""
DB Agent — Dynamic database agent spawned by Admin via conversation.

Modularity design: Admin can create a new DB agent by providing
connection details (Supabase URL + key, or other DB config).
The agent is registered with the dispatcher and persisted in
the dynamic_agents table for future orchestrator use.

Conversation flow:
  Admin: "Create a new DB agent for pharmacy inventory"
  DB Agent: "What is the Supabase URL?"
  Admin: "https://xyz.supabase.co"
  DB Agent: "What is the anon/service key?"
  Admin: "<key>"
  DB Agent: "What department/use-case is this for?"
  Admin: "pharmacy_inventory"
  DB Agent: Registers agent → persists to Supabase → available to orchestrator
"""

import uuid
import logging
from app.agents.base_agent import BaseAgent
from app.core.auth.rbac import HospitalRole

logger = logging.getLogger(__name__)

# In-memory sessions for DB agent creation conversations
_DB_SESSIONS: dict[str, dict] = {}

STAGE_COLLECT_URL    = "collect_url"
STAGE_COLLECT_KEY    = "collect_key"
STAGE_COLLECT_DEPT   = "collect_dept"
STAGE_COLLECT_DESC   = "collect_desc"
STAGE_CONFIRM        = "confirm"
STAGE_DONE           = "done"


class DBAgent(BaseAgent):
    """
    Dynamic DB Agent factory.
    Admin initiates a conversation to configure and spawn a new
    database-connected agent for any use case.
    """

    def __init__(self):
        super().__init__(department="db", name="Dynamic DB Agent Factory")

    def handle(self, task: dict) -> dict:
        action = task.get("action", "").lower()
        context = task.get("context", {})
        user_role = task.get("user_role", "")

        # Only Board or CMO can create new agents
        allowed = {HospitalRole.BOARD.value, HospitalRole.CMO.value, HospitalRole.ADMIN.value}
        if action in ("create agent", "new agent", "spawn agent", "create db agent", "new db"):
            if user_role not in allowed:
                return self._error("Only Board, CMO, or Admin can create new agents.")
            return self._start_or_continue(context, task.get("user_id", "unknown"))

        elif action in ("list agents", "registered agents"):
            return self._list_dynamic_agents()

        else:
            return self._success(
                {"hint": "Actions: 'create agent', 'list agents'"},
                "DB Agent Factory ready.",
            )

    def _start_or_continue(self, context: dict, user_id: str) -> dict:
        session_id = context.get("session_id") or str(uuid.uuid4())
        message = context.get("message", "").strip()

        if session_id not in _DB_SESSIONS:
            _DB_SESSIONS[session_id] = {
                "stage": STAGE_COLLECT_URL,
                "data": {},
                "created_by": user_id,
            }
            return self._ask(
                session_id, STAGE_COLLECT_URL,
                "New DB Agent setup started.\n"
                "What is the Supabase project URL (or other DB connection URL)?\n"
                "Example: https://yourproject.supabase.co",
            )

        session = _DB_SESSIONS[session_id]
        stage = session["stage"]

        if stage == STAGE_COLLECT_URL:
            if not message.startswith("http"):
                return self._ask(session_id, stage, "Please provide a valid URL starting with https://")
            session["data"]["url"] = message
            session["stage"] = STAGE_COLLECT_KEY
            return self._ask(session_id, STAGE_COLLECT_KEY,
                             "Provide the anon/service key for this database.")

        elif stage == STAGE_COLLECT_KEY:
            if len(message) < 10:
                return self._ask(session_id, stage, "Key seems too short. Please provide the full key.")
            session["data"]["key"] = message
            session["stage"] = STAGE_COLLECT_DEPT
            return self._ask(session_id, STAGE_COLLECT_DEPT,
                             "What department or use-case is this agent for?\n"
                             "This becomes the agent's routing identifier (e.g. 'pharmacy_inventory', 'lab_results').")

        elif stage == STAGE_COLLECT_DEPT:
            dept = message.lower().replace(" ", "_")
            session["data"]["department"] = dept
            session["stage"] = STAGE_COLLECT_DESC
            return self._ask(session_id, STAGE_COLLECT_DESC,
                             f"Department set to '{dept}'. Briefly describe what this agent should do.")

        elif stage == STAGE_COLLECT_DESC:
            session["data"]["description"] = message
            session["stage"] = STAGE_CONFIRM
            d = session["data"]
            return self._ask(
                session_id, STAGE_CONFIRM,
                f"Confirm new DB Agent:\n"
                f"  URL:         {d['url']}\n"
                f"  Department:  {d['department']}\n"
                f"  Description: {d['description']}\n\n"
                f"Type 'yes' to create, 'no' to cancel.",
            )

        elif stage == STAGE_CONFIRM:
            if message.lower() not in ("yes", "y"):
                del _DB_SESSIONS[session_id]
                return self._success({"cancelled": True}, "DB Agent creation cancelled.")
            return self._finalize(session_id, session)

        elif stage == STAGE_DONE:
            return self._success({"session_id": session_id}, "Session already complete.")

        return self._error("Unknown stage.")

    def _finalize(self, session_id: str, session: dict) -> dict:
        data = session["data"]
        created_by = session["created_by"]

        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()

            agent_record = {
                "name": f"DB Agent — {data['department']}",
                "department": data["department"],
                "agent_type": "supabase_db",
                "config": {
                    "url": data["url"],
                    # Store key reference only — in production use Vault
                    "key_hint": data["key"][:8] + "...",
                    "description": data["description"],
                },
                "created_by": created_by,
                "is_active": True,
            }
            res = sb.table("dynamic_agents").insert(agent_record).execute()

            # Register a live agent instance with the dispatcher
            from app.core.orchestrator.dispatcher import register_agent
            live_agent = _DynamicDBAgentInstance(
                department=data["department"],
                url=data["url"],
                key=data["key"],
                description=data["description"],
            )
            register_agent(data["department"], live_agent)

            session["stage"] = STAGE_DONE
            return self._success(
                {
                    "session_id": session_id,
                    "agent_id": res.data[0]["id"] if res.data else None,
                    "department": data["department"],
                    "message": (
                        f"DB Agent for '{data['department']}' is now live and registered "
                        f"with the orchestrator. Future queries routed to '{data['department']}' "
                        f"will use this agent."
                    ),
                },
                f"Dynamic DB Agent created for {data['department']}",
            )
        except Exception as e:
            logger.error(f"DB Agent creation failed: {e}")
            return self._error(f"Failed to create DB Agent: {e}")

    def _list_dynamic_agents(self) -> dict:
        try:
            from app.services.supabase_client import get_supabase
            sb = get_supabase()
            res = sb.table("dynamic_agents").select("*").eq("is_active", True).execute()
            return self._success(
                {"agents": res.data, "count": len(res.data)},
                "Dynamic agents retrieved",
            )
        except Exception as e:
            return self._error(f"Failed to list agents: {e}")

    def _ask(self, session_id: str, stage: str, question: str) -> dict:
        self._tasks_handled += 1
        return {
            "status": "conversation",
            "department": self.department,
            "session_id": session_id,
            "stage": stage,
            "message": question,
            "result": {},
            "alerts": [],
        }


class _DynamicDBAgentInstance(BaseAgent):
    """
    A live agent instance created from Admin-provided DB config.
    Executes read queries against the configured Supabase project.
    """

    def __init__(self, department: str, url: str, key: str, description: str):
        super().__init__(department=department, name=f"Dynamic Agent — {department}")
        self._url = url
        self._key = key
        self._description = description

    def handle(self, task: dict) -> dict:
        action = task.get("action", "")
        context = task.get("context", {})
        try:
            from supabase import create_client
            sb = create_client(self._url, self._key)
            table = context.get("table", "")
            if not table:
                return self._success(
                    {"description": self._description, "hint": "Provide 'table' in context to query."},
                    f"Dynamic agent for {self.department} ready.",
                )
            res = sb.table(table).select("*").limit(50).execute()
            return self._success(
                {"table": table, "rows": res.data, "count": len(res.data)},
                f"Query executed on {table}",
            )
        except Exception as e:
            return self._error(f"Dynamic agent query failed: {e}")


db_agent = DBAgent()
