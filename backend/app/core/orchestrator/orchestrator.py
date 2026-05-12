"""
Main Orchestrator — the central brain of the clinical workflow system.

This implements the CORE ORCHESTRATION ENGINE from the system design:

  Lightweight Router (Gemini Flash-Lite) → classifies intent complexity
       ↓ simple path                         ↓ complex path
  Rule Engine / Cached Queries        Main Orchestrator (DeepSeek-R1)
                                              ↓
                                      Agent Dispatcher
                                              ↓
                                  [ICU | ER | Surgery | ...] Agent

DeepSeek-R1 is used for:
  - Task decomposition (breaking a query into sub-tasks)
  - Deciding which department agent should handle it
  - Multi-step workflow planning
  - Handling retries and fallbacks

Gemini Flash-Lite handles the 80-90% simple path directly.
"""

import json
import logging
from typing import Optional

from app.core.llm.router import intent_router, IntentRouter
from app.core.orchestrator.dispatcher import dispatch, list_registered_agents
from app.core.auth.rbac import HospitalRole, has_permission
from app.models.user import TokenPayload
from app.config import settings
from app.core.access_control.engine import get_access_engine, AccessLevel
from app.services.access_audit_logger import get_audit_logger

logger = logging.getLogger(__name__)

# System prompt for DeepSeek-R1 as the orchestrator brain
def _build_orchestrator_system_prompt() -> str:
    """
    Build dynamic orchestrator system prompt that loads departments from database.
    This ensures the system is fully dynamic and not hardcoded.
    """
    # Get available departments from database
    try:
        from app.services.supabase_client import get_supabase
        sb = get_supabase()
        depts_result = sb.table("departments").select("slug, display_name").eq("is_active", True).execute()
        departments = depts_result.data or []
    except Exception as e:
        logger.warning(f"Could not load departments from DB: {e}")
        departments = []
    
    # Build department routing rules dynamically
    dept_rules = []
    for dept in departments:
        slug = dept.get("slug", "")
        display = dept.get("display_name", slug)
        desc = dept.get("description") or f"{display} department"
        dept_rules.append(f"**{display} ({slug})** - {desc}")
    
    dept_rules_text = "\n".join(dept_rules) if dept_rules else "No departments configured yet."
    
    return f"""You are the central AI orchestrator for a hospital clinical workflow system.

Your job is to:
1. Decompose the user's clinical query into a clear plan
2. Identify which hospital department should handle this
3. Extract the specific action and key entities from the query
4. Determine if escalation to a senior role is needed

Respond ONLY in this exact JSON format:
{{
  "department": "<department slug>",
  "action": "<specific action to take>",
  "priority": "<low|medium|high|critical>",
  "requires_escalation": <true|false>,
  "escalation_reason": "<reason if escalation needed, else null>",
  "context": {{
    "<key>": "<value>"
  }},
  "plan_summary": "<one sentence describing what will happen>"
}}

Department routing rules (CRITICAL - follow exactly):

**SYSTEM DEPARTMENTS (Always available):**

**Query Department (query)** - Use "query" for ALL data retrieval:
- Looking up specific records, visits, patients by ID
- Finding who is attending/treating/assigned to a specific patient or visit
- Retrieving data from ANY department table (ICU, ER, pharmacy, radiology, lab, etc.)
- Counting, listing, showing, getting any data
- Keywords: "who is", "who was", "find", "get", "retrieve", "show me", "look up",
  "how many", "count", "list", "status", "available", "attending physician"
- Examples: "who is attending physician for ER-00001", "show me patients with sepsis",
  "find all ER visits today", "how many ICU beds available", "list pharmacy drugs"

**Config Department (config)** - Use "config" for:
- Creating custom roles, defining new role types
- System configuration and setup
- Keywords: "create role", "custom role", "new role", "define role", "add role"

**HR Department (hr)** - Use "hr" for:
- Creating, adding, hiring, onboarding, registering ANY staff member (conversational wizard)
- Keywords: "create doctor", "add nurse", "hire staff", "new employee", "onboard"
- NOTE: For querying staff data (how many, list, available), use "query" department

**Admission Department (admission)** - Use "admission" for:
- Admitting new or existing patients to any hospital department
- Allocating beds in ICU, ER, or any department with beds
- Processing patient admission requests from doctors and nurses
- Keywords: "admit", "admission", "allocate bed", "assign bed", "new patient", "admit patient", "bed allocation"
- NOTE: Only nurse and doctor roles can initiate admissions

**Encounter Department (encounter)** - Use "encounter" for:
- Creating, viewing, or closing clinical visits/encounters
- Adding ICD-10 diagnosis codes to a visit
- Encounter history for a patient
- Keywords: "create encounter", "close encounter", "encounter for", "add diagnosis", "encounter history", "ENC-" record IDs
- NOTE: Doctors and nurses can create; only doctors can close

**Billing Department (billing)** - Use "billing" for:
- Adding procedure charges (CPT codes) to an encounter
- Generating invoices from encounter charges
- Submitting insurance claims
- Posting payments and adjustments
- Managing patient insurance policies
- Keywords: "add charge", "generate invoice", "submit claim", "post payment", "insurance coverage", CLM-/INV-/POL- record IDs
- NOTE: Doctors can add charges; Admin/Board handle invoices, claims, and payments

**DB Department (db)** - Use "db" for:
- Creating new database agents, connecting to external databases
- Keywords: "create agent", "new database", "connect to database", "spawn agent"

**HOSPITAL DEPARTMENTS (Configured by hospital):**

{dept_rules_text}

Priority rules:
- critical: life-threatening, immediate action needed
- high: urgent clinical need
- medium: scheduled clinical task or administrative action
- low: routine administrative task

CRITICAL ROUTING RULES:
1. **ALL data queries → "query" department** (who is, find, get, show, retrieve, how many, count, list, status, available)
2. **Creating/hiring staff → "hr" department** (conversational wizard)
3. **System config → "config" department**
4. **Database agents → "db" department**
5. **Any query with record ID (ER-XXXXX, P-XXXXX, ICU-XX) → "query" department**

Examples:
- "Who is attending physician for ER-00001" → department: "query"
- "Find all patients with sepsis" → department: "query"
- "How many ICU beds available" → department: "query"
- "Show me pharmacy inventory" → department: "query"
- "List all staff on duty" → department: "query"
- "Create doctor Saif" → department: "hr"
- "Create a new database agent" → department: "db"
- "Create custom role" → department: "config"
- "Admit patient to ICU" → department: "admission"
- "Allocate a bed for new patient" → department: "admission"
- "Admit a new patient to ER" → department: "admission"
"""





class ClinicalOrchestrator:
    """
    Central orchestrator that coordinates the clinical workflow system.

    Flow:
    1. Gemini Flash-Lite classifies query complexity
    2. Simple queries (80-90%) go directly to rule/cache layer → fast response
    3. Complex queries route to DeepSeek-R1 for task decomposition
    4. DeepSeek-R1 decides which department agent handles the task
    5. Agent Dispatcher routes to the correct departmental agent
    6. Result aggregated and returned with full reasoning chain
    """

    def __init__(self):
        self.router: IntentRouter = intent_router
        self.access_engine = get_access_engine()
        self.audit_logger = get_audit_logger()

    def _build_persona_header(self, user: TokenPayload, constraints: Optional[dict] = None) -> str:
        """
        Build a persona header injected into every LLM call for this user.
        Ensures the AI always knows who it's talking to and what's restricted.
        """
        restricted = []
        custom = ""
        if constraints:
            restricted = constraints.get("restricted_departments", [])
            custom = constraints.get("custom_instructions", "")

        # Also include JWT-embedded restrictions
        if user.restrictions:
            restricted = list(set(restricted + user.restrictions))

        header = (
            f"You are the Personal Clinical AI Agent for {user.full_name}. "
            f"Address them as 'Hi, {user.full_name.split()[0]}'. "
            f"They hold the role of '{user.role.value}' in the '{user.department.value}' department. "
            f"You are authorized to assist with {user.department.value} department data."
        )
        if restricted:
            header += f" You are STRICTLY FORBIDDEN from accessing or discussing: {', '.join(restricted)}."
        if custom:
            header += f" Additional instruction: {custom}"
        return header

    def _get_persona_constraints(self, user: TokenPayload) -> Optional[dict]:
        """Fetch persona constraints from Supabase for this user."""
        try:
            from app.core.auth.jwt_handler import get_persona_constraints
            return get_persona_constraints(user.sub)
        except Exception:
            return None

    def _check_access(self, user: TokenPayload, department: str, action: str = "view") -> dict:
        """
        Enforce RBAC using the Access Control Engine before dispatching to an agent.
        
        Returns:
            dict with 'granted' (bool), 'decision' (AccessDecision), and 'reason' (str)
        """
        # Use the access control engine to check permissions
        decision = self.access_engine.check_access(
            user=user,
            target_department=department,
            action=action,
            resource_type="department_data"
        )
        
        return {
            "granted": decision.granted,
            "decision": decision,
            "reason": decision.reason or "Access granted"
        }

    async def _decompose_with_deepseek(
        self, query: str, user: TokenPayload
    ) -> dict:
        """
        Use DeepSeek-R1 to decompose a complex query into a structured plan.
        Injects persona header so the model knows who it's planning for.
        """
        constraints = self._get_persona_constraints(user)
        persona_header = self._build_persona_header(user, constraints)

        context_prompt = (
            f"{persona_header}\n\n"
            f"User role: {user.role.value}\n"
            f"User department: {user.department.value}\n"
            f"Query: {query}\n\n"
            "Decompose this clinical query into a structured action plan."
        )

        # Build dynamic system prompt with current departments
        dynamic_prompt = _build_orchestrator_system_prompt()

        response = await self.router.route_query(
            query=context_prompt,
            messages=[{"role": "user", "content": context_prompt}],
            force_tier="high_reasoning",  # Always use DeepSeek-R1 for orchestration
            system_prompt=dynamic_prompt,
        )

        # Parse the JSON response from DeepSeek-R1
        try:
            content = response.content.strip()
            
            # Strip markdown code fences if present
            if "```json" in content:
                content = content.split("```json")[1].split("```")[0].strip()
            elif "```" in content:
                content = content.split("```")[1].split("```")[0].strip()
            
            # Try to extract JSON if there's text before/after
            # Look for the first { and last }
            start_idx = content.find("{")
            end_idx = content.rfind("}")
            if start_idx != -1 and end_idx != -1:
                content = content[start_idx:end_idx+1]
            
            plan = json.loads(content)
            
            # Validate required fields
            if "department" not in plan:
                raise ValueError("Missing 'department' field in response")
                
        except (json.JSONDecodeError, IndexError, KeyError, ValueError) as e:
            logger.warning(f"Could not parse DeepSeek-R1 JSON response: {e}")
            logger.debug(f"Raw response: {response.content[:500]}")
            plan = {
                "department": user.department.value,
                "action": query,
                "priority": "medium",
                "requires_escalation": False,
                "escalation_reason": None,
                "context": {},
                "plan_summary": f"Processing query: {query[:100]}",
            }

        # Post-processing: Validate the plan has required fields
        if "department" not in plan:
            logger.warning("DeepSeek-R1 plan missing department field, using user's department")
            plan["department"] = user.department.value
        
        return plan

    async def process(
        self,
        query: str,
        user: TokenPayload,
        force_complex: bool = False,
        first_session: bool = False,
        conversation_history: Optional[list[dict]] = None,
    ) -> dict:
        """
        Main entry point — process a clinical workflow request.

        ROUTING ARCHITECTURE (Consensus Voting):
        1. HIGH and LOW reasoning models BOTH vote on routing independently
        2. If they AGREE → route immediately (high confidence)
        3. If they DISAGREE → HIGH reasoning model gets a tiebreaker vote
        4. RBAC check enforces access control after routing
        5. Agent dispatcher sends to the correct departmental agent

        Args:
            query: The user's clinical query or request.
            user: JWT payload with role and department context.
            force_complex: Force DeepSeek-R1 path even for simple queries.
            first_session: If True, prepend a personalized greeting.
            conversation_history: Previous messages for conversation context.
        """
        # Personalized greeting on first session init
        greeting = None
        if first_session:
            constraints = self._get_persona_constraints(user)
            restricted = constraints.get("restricted_departments", []) if constraints else []
            greeting = (
                f"Hi, {user.full_name.split()[0]}! Welcome back to ClinicalOS. "
                f"I'm your personal AI agent for the {user.department.value.upper()} department. "
                + (f"Note: access to {', '.join(restricted)} is restricted for your account. " if restricted else "")
                + "How can I assist you today?"
            )

        # ── Conversational follow-up check ────────────────────────────────────
        # Very short yes/no follow-ups should continue in the same agent
        if conversation_history and self._is_followup_query(query, conversation_history):
            last_msg = conversation_history[-1] if conversation_history else None
            if last_msg:
                routed_to = last_msg.get("routed_to", "")
                if routed_to:
                    followup_phrases = ["yes", "yeah", "sure", "ok", "okay", "show me",
                                        "tell me more", "all visits", "full details", "more info"]
                    q_lower = query.lower().strip()
                    if any(p in q_lower for p in followup_phrases) and len(query.split()) <= 5:
                        logger.info(f"[Orchestrator] Follow-up detected, routing to previous: {routed_to}")
                        return await self._dispatch_direct(routed_to, query, user, greeting, conversation_history)

        # ── Step 1: Consensus routing — both models vote ──────────────────────
        from app.core.llm.consensus_router import consensus_router

        routing_result = await consensus_router.route(
            query=query,
            user_role=user.role.value,
            user_department=user.department.value,
        )

        target_dept = routing_result["department"]
        routing_method = routing_result["method"]

        logger.info(
            f"[Orchestrator] Consensus routing: dept={target_dept}, "
            f"method={routing_method}, latency={routing_result['total_latency_ms']:.0f}ms"
        )

        # ── Step 2: RBAC check before dispatching ─────────────────────────────
        access_check = self._check_access(user, target_dept, query)

        if not access_check["granted"]:
            # Log access denial
            self.audit_logger.log_access_denied_sync(
                user=user,
                target_department=target_dept,
                resource_type="department_data",
                denial_reason=access_check["reason"]
            )

            return {
                "path": "blocked",
                "status": "access_denied",
                "error": access_check["reason"],
                "your_role": user.role.value,
                "your_department": user.department.value,
                "requested_department": target_dept,
                "routing": routing_result,
                "help": "Contact your department head or CMO if you need access to this information",
            }

        # Log access granted
        self.audit_logger.log_access_granted_sync(
            user=user,
            target_department=target_dept,
            resource_type="department_data",
            access_level=access_check["decision"].access_level
        )

        # ── Step 3: Dispatch to the departmental agent ────────────────────────
        # IMPORTANT: dispatch() → agent.handle() is synchronous and may internally
        # call asyncio.run_coroutine_threadsafe().result() (e.g., MCP path in QueryAgent).
        # If we call dispatch() directly in this async function, it blocks the event loop
        # thread, preventing the scheduled MCP coroutine from running → deadlock.
        # Fix: run dispatch() in a thread via run_in_executor so the event loop stays free.
        import asyncio as _aio
        task_payload = {
            "action": query,
            "priority": "medium",
            "context": {
                "conversation_history": conversation_history,
            },
            "user_role": user.role.value,
            "user_id": user.sub,
            "user_department": user.department.value,
            "requires_escalation": False,
        }

        loop = _aio.get_event_loop()
        agent_result = await loop.run_in_executor(
            None, lambda: dispatch(target_dept, task_payload)
        )

        # If the agent returned a conversation status, bubble it up to the frontend
        if isinstance(agent_result, dict):
            # Direct conversation status
            if agent_result.get("status") == "conversation":
                result = {
                    "status": "conversation",
                    "session_id": agent_result.get("session_id"),
                    "stage": agent_result.get("stage"),
                    "message": agent_result.get("message"),
                    "department": target_dept,
                    "routing": routing_result,
                    "agent_result": agent_result,
                }
                # Inject wizard field metadata on the very first wizard turn
                # (stage == the initial stage that starts the wizard)
                try:
                    from app.services.wizard_fields import get_wizard_fields
                    wizard_def = get_wizard_fields(target_dept)
                    if wizard_def:
                        result["wizard_fields"] = wizard_def
                except Exception:
                    pass
                if greeting:
                    result["greeting"] = greeting
                return result
            # Nested session_id in result (HR agent pattern)
            elif agent_result.get("result", {}).get("session_id"):
                result = {
                    "status": "conversation",
                    "session_id": agent_result["result"]["session_id"],
                    "stage": agent_result["result"].get("stage"),
                    "message": agent_result["result"].get("question") or agent_result.get("message"),
                    "department": target_dept,
                    "routing": routing_result,
                    "agent_result": agent_result,
                }
                try:
                    from app.services.wizard_fields import get_wizard_fields
                    wizard_def = get_wizard_fields(target_dept)
                    if wizard_def:
                        result["wizard_fields"] = wizard_def
                except Exception:
                    pass
                if greeting:
                    result["greeting"] = greeting
                return result

        # ── Step 4: Build final response ─────────────────────────────────────
        result = {
            "path": f"consensus_{routing_method}",
            "model_used": routing_result.get("high_vote", {}).get("model", "consensus"),
            "tier": "consensus",
            "department_dispatched": target_dept,
            "routing": routing_result,
            "agent_result": agent_result,
        }
        # Bubble up agent message/status/path so frontend finds them directly
        if isinstance(agent_result, dict):
            if agent_result.get("message"):
                result["message"] = agent_result["message"]
            if agent_result.get("status"):
                result["status"] = agent_result["status"]
            inner_path = agent_result.get("result", {}).get("path")
            if inner_path:
                result["path"] = inner_path
        if greeting:
            result["greeting"] = greeting
        return result

    def _check_early_routing(self, query: str, conversation_history: Optional[list[dict]] = None) -> Optional[str]:
        """
        Check if the query matches obvious patterns that don't need LLM classification.
        Returns department name if matched, None otherwise.
        
        Also checks conversation context for follow-up queries.
        
        NOTE: Only route to system agents (hr, db, config) or query agent.
        Never route directly to department agents - let query agent handle RBAC.
        """
        import re
        query_lower = query.lower()

        # ── Check for follow-up queries ───────────────────────────────────────
        if conversation_history:
            logger.info(f"[Orchestrator] Checking follow-up with {len(conversation_history)} history items")
            
            if self._is_followup_query(query, conversation_history):
                # If previous message was routed to query agent, this might be too
                last_msg = conversation_history[-1] if conversation_history else None
                if last_msg:
                    routed_to = last_msg.get("routed_to", "unknown")
                    logger.info(f"[Orchestrator] Detected follow-up query. Last message routed_to: {routed_to}")
                    
                    if routed_to == "query":
                        # Check if this is a follow-up like "yes", "show me all", "tell me more"
                        followup_phrases = ["yes", "yeah", "sure", "ok", "okay", "show me", 
                                          "tell me more", "all visits", "full details", "more info"]
                        if any(p in query_lower for p in followup_phrases) and len(query.split()) <= 5:
                            logger.info(f"[Orchestrator] Routing follow-up '{query}' to query agent")
                            return "query"
        else:
            logger.info(f"[Orchestrator] No conversation history provided for query: '{query}'")

        # ── Prescription patterns (highest priority — before billing & encounter) ──
        # 'generate prescription' must reach PrescriptionAgent, not BillingAgent.
        prescription_patterns = [
            "generate prescription", "new prescription", "write prescription",
            "create prescription", "prescription for",
            "show prescription", "list prescription", "view prescription",
            "show rx", "view rx", "prescriptions for",
        ]
        if any(p in query_lower for p in prescription_patterns):
            return "prescription"
        if re.search(r'\brx-\d{8}-[a-z0-9]+', query_lower):
            return "prescription"

        # ── Billing patterns (MUST come BEFORE encounter patterns) ─────────────
        # 'add charge 99213 to ENC-...' contains 'ENC-' which would be
        # swallowed by the encounter ENC- regex if billing came second.
        billing_patterns = [
            "add charge", "post charge", "add procedure",
            "generate invoice", "create invoice",
            "submit claim", "generate claim", "file claim",
            "post payment", "record payment",
            "add insurance", "show insurance", "insurance coverage",
            "billing for", "invoice for", "claim for",
        ]
        if any(p in query_lower for p in billing_patterns):
            return "billing"

        # Also catch standalone CLM-/INV-/POL- record lookups
        if re.search(r'\b(clm|inv|pol)-[a-z0-9-]+', query_lower):
            return "billing"

        # ── Encounter patterns (MUST come before patient-ID regex) ────────────
        # 'create encounter for P-1001' contains 'P-1001' which would
        # otherwise be swallowed by the patient-ID→query rule below.
        encounter_patterns = [
            "create encounter", "new encounter", "open encounter",
            "start encounter", "encounter for", "close encounter",
            "add diagnosis", "view encounter", "show encounter",
            "encounter history", "list encounter", "encounter summary",
        ]
        if any(p in query_lower for p in encounter_patterns):
            return "encounter"

        # Catch standalone ENC- record lookups (only if no billing verb present)
        if re.search(r'\benc-\d{8}-[a-z0-9]+', query_lower):
            return "encounter"

        # ── Admission patterns (BEFORE patient-ID regex) ──────────────────────
        # 'admit patient P-1001' contains 'patient' + digits which the regex
        # below would intercept and send to query. Admission must come first.
        admission_patterns = [
            "admit patient", "admit a patient", "admit new patient",
            "patient admission", "new admission", "allocate bed",
            "assign bed", "bed allocation", "add patient to",
            "discharge patient", "discharge p-",
        ]
        if any(p in query_lower for p in admission_patterns):
            return "admission"

        # Also catch standalone 'admit' (but not past-tense)
        if "admit" in query_lower and not any(
            p in query_lower for p in ["was admitted", "has been admitted", "when admitted", "admitted on"]
        ):
            return "admission"

        # ── Specific record ID lookup → query agent ──────────────────────────
        # Matches: ER-00001, ICU-BED-001, P-0446, MRN-123, etc.
        # NOTE: kept AFTER action patterns to prevent 'create encounter for P-1001'
        # from being intercepted here.
        if re.search(r'\b(er|icu|mrn|visit|patient|p)[-\s]?[a-z]*[-\s]?\d+', query_lower):
            return "query"

        # ── Attending physician / nurse assignment queries → query agent ──────
        attending_phrases = [
            "attending physician", "attending doctor", "who is attending",
            "who is the doctor", "who is the physician", "who treated",
            "visit_id", "visit id",
        ]
        if any(p in query_lower for p in attending_phrases):
            return "query"

        # ── Generic data retrieval phrases → query agent ──────────────────────
        retrieval_phrases = [
            "show me", "find all", "get all", "retrieve", "look up",
            "list all", "how many", "count", "total", "number of",
        ]
        if any(p in query_lower for p in retrieval_phrases):
            return "query"

        # ── Admission patterns: already handled above (before patient-ID regex) ─

        # ── Config patterns: custom role creation ─────────────────────────────
        config_patterns = ["create role", "custom role", "new role", "define role",
                           "add role", "create custom"]
        if any(p in query_lower for p in config_patterns):
            return "config"

        # ── HR patterns: creating/adding/hiring staff ─────────────────────────
        # Only route to HR for conversational staff creation wizard
        hr_create_patterns = [
            ("create", "doctor"), ("create", "nurse"), ("create", "staff"),
            ("add",    "doctor"), ("add",    "nurse"), ("add",    "staff"),
            ("hire",   "doctor"), ("hire",   "nurse"), ("hire",    "staff"),
            ("onboard","doctor"),("onboard", "nurse"), ("onboard","staff"),
            ("register","doctor"),("register","nurse"),("register","staff"),
        ]
        for word1, word2 in hr_create_patterns:
            if word1 in query_lower and word2 in query_lower:
                return "hr"

        # ── DB patterns: creating database agents ─────────────────────────────
        db_patterns = ["create agent", "new agent", "spawn agent",
                       "create db", "new database"]
        if any(p in query_lower for p in db_patterns):
            return "db"

        # ── All other data queries → query agent ──────────────────────────────
        # Any query with data-related keywords goes to query agent
        # Query agent handles RBAC and table access dynamically
        data_keywords = [
            "bed", "beds", "patient", "patients", "ventilator", "capacity", "occupancy",
            "drug", "medication", "prescription", "inventory", "pharmacy",
            "surgery", "operation", "procedure", "operating room",
            "budget", "billing", "revenue", "cost", "finance",
            "lab", "test", "result", "radiology", "xray", "scan",
            "nurse", "doctor", "staff", "employee", "salary", "payroll",
            "audit", "compliance", "report", "log",
            "available", "status", "schedule", "discharge",
        ]
        
        if any(kw in query_lower for kw in data_keywords):
            return "query"

        return None

    def _is_followup_query(self, message: str, conversation_history: list[dict]) -> bool:
        """Check if this message is a follow-up to a previous query."""
        if not conversation_history:
            return False
        
        q = message.lower().strip()
        
        # Very short responses are likely follow-ups
        if len(q.split()) <= 3:
            followup_words = ["yes", "yeah", "yep", "sure", "ok", "okay", "no", "nope"]
            if any(q.startswith(w) for w in followup_words):
                return True
        
        return False

    async def _dispatch_direct(
        self, department: str, query: str, user: TokenPayload, greeting: Optional[str], conversation_history: Optional[list[dict]] = None
    ) -> dict:
        """
        Dispatch directly to an agent without LLM classification.
        Used for early-routed queries that match obvious patterns.
        """
        # RBAC check using Access Control Engine
        access_check = self._check_access(user, department, query)
        
        if not access_check["granted"]:
            # Log access denial
            self.audit_logger.log_access_denied_sync(
                user=user,
                target_department=department,
                resource_type="department_data",
                denial_reason=access_check["reason"]
            )
            
            return {
                "path": "blocked",
                "status": "access_denied",
                "error": access_check["reason"],
                "your_role": user.role.value,
                "your_department": user.department.value,
                "requested_department": department,
                "help": "Contact your department head or CMO if you need access to this information",
            }
        
        # Log access granted
        self.audit_logger.log_access_granted_sync(
            user=user,
            target_department=department,
            resource_type="department_data",
            access_level=access_check["decision"].access_level
        )

        # Build task payload
        task_payload = {
            "action": query,
            "priority": "medium",
            "context": {
                "conversation_history": conversation_history,  # Pass conversation context
            },
            "user_role": user.role.value,
            "user_id": user.sub,
            "user_department": user.department.value,
            "requires_escalation": False,
        }

        agent_result = dispatch(department, task_payload)

        # Check for conversation status
        if isinstance(agent_result, dict) and agent_result.get("status") == "conversation":
            result = {
                "status": "conversation",
                "session_id": agent_result.get("session_id"),
                "stage": agent_result.get("stage"),
                "message": agent_result.get("message"),
                "department": department,
                "agent_result": agent_result,
            }
            try:
                from app.services.wizard_fields import get_wizard_fields
                wizard_def = get_wizard_fields(department)
                if wizard_def:
                    result["wizard_fields"] = wizard_def
            except Exception:
                pass
            if greeting:
                result["greeting"] = greeting
            return result

        # Standard response — bubble up agent message/status for direct access
        result = {
            "path": agent_result.get("result", {}).get("path") or "early_route" if isinstance(agent_result, dict) else "early_route",
            "model_used": "pattern_match",
            "tier": "direct",
            "complexity_score": 1.0,
            "department_dispatched": department,
            "agent_result": agent_result,
        }
        # Bubble up key fields so frontend doesn't have to dig into agent_result
        if isinstance(agent_result, dict):
            if agent_result.get("message"):
                result["message"] = agent_result["message"]
            if agent_result.get("status"):
                result["status"] = agent_result["status"]
            # Bubble up the data path (gemini_flash / deepseek_r1)
            inner_path = agent_result.get("result", {}).get("path")
            if inner_path:
                result["path"] = inner_path
        if greeting:
            result["greeting"] = greeting
        return result


# Singleton orchestrator instance
orchestrator = ClinicalOrchestrator()
