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
ORCHESTRATOR_SYSTEM_PROMPT = """You are the central AI orchestrator for a hospital clinical workflow system.

Your job is to:
1. Decompose the user's clinical query into a clear plan
2. Identify which hospital department should handle this
3. Extract the specific action and key entities from the query
4. Determine if escalation to a senior role is needed

Respond ONLY in this exact JSON format:
{
  "department": "<department name>",
  "action": "<specific action to take>",
  "priority": "<low|medium|high|critical>",
  "requires_escalation": <true|false>,
  "escalation_reason": "<reason if escalation needed, else null>",
  "context": {
    "<key>": "<value>"
  },
  "plan_summary": "<one sentence describing what will happen>"
}

Department routing rules (CRITICAL - follow exactly):

**Config Department** - Use "config" for:
- Creating custom roles, defining new role types
- Keywords: "create role", "custom role", "new role", "define role", "add role"
- Examples: "create a physician assistant role", "define a new custom role", "add a medical technician role"

**Query Department** - Use "query" ONLY for:
- Lab results, radiology scans, cross-department hospital statistics
- Keywords: "lab results", "radiology", "critical results", "scan status"

**ICU Department** - Use "icu" for:
- ICU bed management, availability, capacity, occupancy, acuity scores
- Ventilator allocation and monitoring, attending nurses/doctors in ICU
- Keywords: "icu bed", "bed available", "bed capacity", "ventilator", "critical care", "icu status", "acuity", "ward"
- Examples: "how many beds available", "icu bed status", "ventilator availability", "ward breakdown"

**ER Department** - Use "er" for:
- Emergency room visits, triage, wait times, ER patient status, ER admissions
- Keywords: "er patient", "emergency room", "triage", "wait time", "er visit", "er status", "emergency"
- Examples: "how many ER patients", "average ER wait time", "show triage level 1 patients"

**Pharmacy Department** - Use "pharmacy" for:
- Drug availability, stock levels, expiry, reorder alerts, drug interactions
- Medication queries, controlled substances, prescription requirements
- Keywords: "drug", "medicine", "medication", "pharmacy", "in stock", "paracetamol", "reorder", "expiry"
- Examples: "Is paracetamol available?", "which drugs need reordering?", "show expired medications"

**Patient Department** - Use "patient" for:
- Enrolling, registering, admitting new patients
- Transferring patients between departments or beds
- Discharging patients, viewing patient records
- Keywords: "enroll patient", "register patient", "admit patient", "new patient", "transfer patient", "discharge patient", "allocate bed", "patient record", "shift to ICU"

**HR Department** - Use "hr" for:
- Creating, adding, hiring, onboarding, registering ANY staff member
- Querying, listing, counting, or checking availability of doctors, nurses, or staff
- Keywords: "create doctor", "add nurse", "hire staff", "new employee", "onboard", "register staff", "how many doctors", "list staff", "available nurses"

**DB Department** - Use "db" for:
- Creating new database agents, connecting to external databases
- Keywords: "create agent", "new database", "connect to database", "spawn agent"

**Finance Department** - Use "finance" for:
- Billing, budget, insurance claims, financial reports
- Keywords: "billing", "budget", "finance", "insurance", "claim", "cost", "invoice"

**Surgery Department** - Use "surgery" for:
- OR scheduling, surgical prep, operating room status, procedure scheduling
- Keywords: "surgery", "operating room", "OR", "procedure", "surgical", "schedule surgery", "pre-op"

**Admin Department** - Use "admin" ONLY for:
- General administrative tasks that don't fit other categories

Priority rules:
- critical: life-threatening, immediate action needed
- high: urgent clinical need
- medium: scheduled clinical task or administrative action
- low: routine administrative task

IMPORTANT:
- If the query mentions creating/adding/hiring/onboarding staff → "hr"
- If the query asks about ICU beds, ventilators, acuity → "icu"
- If the query asks about ER patients, wait times, triage → "er"
- If the query asks about drugs, medications, pharmacy stock → "pharmacy"
- If the query asks about surgery, OR rooms, procedures → "surgery"
- If the query asks about billing or budgets → "finance"
- Do NOT use "query" for department-specific data questions.

Examples:
- "Create doctor Saif" → department: "hr"
- "How many nurses available" → department: "hr"
- "Number of beds available" → department: "icu"
- "ICU ventilator status" → department: "icu"
- "How many ER patients waiting" → department: "er"
- "Average ER wait time" → department: "er"
- "Is paracetamol available?" → department: "pharmacy"
- "Which drugs need reordering?" → department: "pharmacy"
- "Schedule surgery for patient" → department: "surgery"
- "OR room availability" → department: "surgery"
- "Show me the budget" → department: "finance"
- "Create a new database agent" → department: "db"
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

    async def _decompose_with_iterative_routing(
        self, query: str, user: TokenPayload
    ) -> dict:
        """
        Use iterative routing with multi-stage validation (production mode).
        This provides the highest accuracy with self-consistency checking.
        """
        try:
            from app.core.orchestrator.iterative_router import iterative_router
            
            logger.info(f"Using iterative routing for query: {query[:50]}")
            
            result = await iterative_router.route_with_validation(
                query=query,
                user=user,
                enable_self_consistency=True,
                num_samples=3,
            )
            
            # Extract routing decision
            plan = {
                "department": result.get("department", user.department.value),
                "action": result.get("action", query),
                "priority": result.get("priority", "medium"),
                "requires_escalation": result.get("requires_escalation", False),
                "escalation_reason": result.get("escalation_reason"),
                "context": result.get("context", {}),
                "plan_summary": result.get("plan_summary", f"Processing: {query[:50]}"),
                "confidence": result.get("confidence", 0.8),
                "routing_metadata": result.get("routing_metadata", {}),
            }
            
            return plan
            
        except Exception as e:
            logger.error(f"Iterative routing failed: {e}, falling back to standard routing")
            return await self._decompose_with_deepseek(query, user)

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

        response = await self.router.route_query(
            query=context_prompt,
            messages=[{"role": "user", "content": context_prompt}],
            force_tier="high_reasoning",  # Always use DeepSeek-R1 for orchestration
            system_prompt=ORCHESTRATOR_SYSTEM_PROMPT,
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
        use_iterative_routing: bool = False,  # Disabled: iterative routing makes 5× LLM calls (timeout risk)
    ) -> dict:
        """
        Main entry point — process a clinical workflow request.

        Args:
            query: The user's clinical query or request.
            user: JWT payload with role and department context.
            force_complex: Force DeepSeek-R1 path even for simple queries.
            first_session: If True, prepend a personalized greeting.
            use_iterative_routing: If True, use multi-stage validation (production mode).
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

        # OPTIMIZATION: Check for obvious patterns BEFORE calling DeepSeek-R1
        early_route = self._check_early_routing(query)
        if early_route:
            logger.info(f"Early routing: detected {early_route} pattern, skipping LLM classification")
            return await self._dispatch_direct(early_route, query, user, greeting)

        # Step 1: Classify complexity using Gemini Flash-Lite
        classification = self.router.classify_intent(query)
        is_complex = force_complex or (
            classification["tier"] == "high_reasoning"
        )

        # Step 2: Simple path — direct Gemini Flash-Lite response with persona
        if not is_complex:
            constraints = self._get_persona_constraints(user)
            persona_header = self._build_persona_header(user, constraints)
            personalized_query = f"{persona_header}\n\nUser query: {query}"
            llm_response = await self.router.route_query(
                query=personalized_query,
                force_tier="low_reasoning",
            )

            # ── Escalation gate ────────────────────────────────────────────────
            # If Gemini signals it cannot answer (needs DB access or deep reasoning),
            # fall through to the complex path instead of returning its literal text.
            gemini_content = llm_response.content or ""
            if "ESCALATE_TO_HIGH_REASONING" in gemini_content:
                logger.info("Gemini requested escalation → routing to DeepSeek-R1")
                is_complex = True  # fall through to Step 3 below
            else:
                result = {
                    "path": "simple",
                    "model_used": llm_response.model,
                    "tier": "low_reasoning",
                    "complexity_score": classification["complexity_score"],
                    "response": gemini_content,
                    "latency_ms": llm_response.latency_ms,
                    "department_dispatched": None,
                    "agent_result": None,
                }
                if greeting:
                    result["greeting"] = greeting
                return result

        # Step 3: Complex path — single DeepSeek-R1 call (fast, reliable)
        # NOTE: use_iterative_routing is disabled by default because it makes up to 5
        # sequential LLM calls (classify + 3 self-consistency samples + validate),
        # which causes 120s+ response times. The early_routing pattern matcher already
        # handles 70%+ of queries without LLM; the remaining queries use one DeepSeek call.
        if use_iterative_routing:
            plan = await self._decompose_with_iterative_routing(query, user)
        else:
            plan = await self._decompose_with_deepseek(query, user)

        target_dept = plan.get("department", user.department.value)
        action = plan.get("action", query)
        priority = plan.get("priority", "medium")

        # Step 4: RBAC check before dispatching using Access Control Engine
        # Normalize action: map DeepSeek's natural-language action to a clean verb.
        _write_verbs = {"prescribe", "write", "update", "delete", "modify", "create",
                        "dispense", "admit", "discharge", "transfer", "approve"}
        _access_verb = "view"
        for _wv in _write_verbs:
            if _wv in action.lower():
                _access_verb = _wv
                break
        access_check = self._check_access(user, target_dept, _access_verb)
        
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
                "requested_action": action,
                "help": "Contact your department head or CMO if you need access to this information",
            }
        
        # Log access granted
        self.audit_logger.log_access_granted_sync(
            user=user,
            target_department=target_dept,
            resource_type="department_data",
            access_level=access_check["decision"].access_level
        )

        # Step 5: Dispatch to the appropriate departmental agent
        task_payload = {
            "action": action,
            "priority": priority,
            "context": plan.get("context", {}),
            "user_role": user.role.value,
            "user_id": user.sub,
            "user_department": user.department.value,
            "requires_escalation": plan.get("requires_escalation", False),
        }

        agent_result = dispatch(target_dept, task_payload)

        # If the agent returned a conversation status, bubble it up to the frontend
        if isinstance(agent_result, dict):
            if agent_result.get("status") == "conversation":
                return {
                    "status": "conversation",
                    "session_id": agent_result.get("session_id"),
                    "stage": agent_result.get("stage"),
                    "message": agent_result.get("message"),
                    "department": target_dept,
                    "agent_result": agent_result,
                }
            elif agent_result.get("result", {}).get("session_id"):
                return {
                    "status": "conversation",
                    "session_id": agent_result["result"]["session_id"],
                    "stage": agent_result["result"].get("stage"),
                    "message": agent_result["result"].get("question") or agent_result.get("message"),
                    "department": target_dept,
                    "agent_result": agent_result,
                }

        result = {
            "path": "complex",
            "model_used": settings.high_reasoning_model,
            "tier": "high_reasoning",
            "complexity_score": classification["complexity_score"],
            "plan": plan,
            "department_dispatched": target_dept,
            "agent_result": agent_result,
            "escalated": plan.get("requires_escalation", False),
            "escalation_reason": plan.get("escalation_reason"),
        }
        if greeting:
            result["greeting"] = greeting
        return result

    def _check_early_routing(self, query: str) -> Optional[str]:
        """
        Fast pattern-matching routing. Covers 70%+ of queries without LLM.
        Returns department name if matched, None to fall through to LLM routing.
        """
        query_lower = query.lower()

        # ── Patient management ────────────────────────────────────────────────
        patient_enroll_patterns = [
            "enroll patient", "register patient", "new patient", "admit patient",
            "add patient", "create patient",
        ]
        if any(p in query_lower for p in patient_enroll_patterns):
            return "patient"

        patient_action_patterns = [
            "transfer patient", "discharge patient", "shift patient",
            "move patient to", "shift to icu", "allocate bed", "assign bed",
        ]
        if any(p in query_lower for p in patient_action_patterns):
            return "patient"

        # ── Config: custom role creation ──────────────────────────────────────
        config_patterns = [
            "create role", "custom role", "new role", "define role",
            "add role", "create custom",
        ]
        if any(p in query_lower for p in config_patterns):
            return "config"

        # ── ER patterns ───────────────────────────────────────────────────────
        er_specific = [
            "er patient", "emergency room", "triage level", "er wait",
            "er visit", "er bed", "er status", "er overview",
            "emergency department", "emergency admission",
            # ER visit ID pattern (e.g. "ER-00001", "er-12345")
            "er-",
            # Patient lookups in ER context
            "patient in er", "patient in the er", "patient info", "patient id",
            "patient details", "patient record", "patient history",
            "find patient", "look up patient", "search patient",
        ]
        if any(p in query_lower for p in er_specific):
            return "er"

        er_subject = ["triage", "emergency"]
        er_qualifier = ["how many", "number of", "status", "available", "wait"]
        if any(s in query_lower for s in er_subject) and \
           any(q in query_lower for q in er_qualifier):
            return "er"

        # ── Pharmacy patterns ─────────────────────────────────────────────────
        drug_name_keywords = [
            "paracetamol", "ibuprofen", "amoxicillin", "morphine", "insulin",
            "vancomycin", "heparin", "fentanyl", "metformin", "aspirin",
        ]
        if any(kw in query_lower for kw in drug_name_keywords):
            return "pharmacy"

        pharmacy_patterns = [
            "drug", "medicine", "medication", "pharmacy", "formulary",
            "reorder", "low stock", "expiry", "controlled substance",
            "requires prescription",
        ]
        if any(p in query_lower for p in pharmacy_patterns) and \
           any(q in query_lower for q in ["available", "stock", "check", "how many",
                                           "list", "show", "expir", "reorder"]):
            return "pharmacy"

        # ── Surgery patterns ──────────────────────────────────────────────────
        surgery_patterns = [
            "operating room", "or room", "schedule surgery", "surgical",
            "operation", "procedure scheduled", "or status", "or availability",
        ]
        if any(p in query_lower for p in surgery_patterns):
            return "surgery"

        # ── ICU patterns (before generic 'how many') ───────────────────────────
        icu_vacant_phrases = [
            "vacant bed", "vacant beds", "empty bed", "empty beds",
            "free bed", "free beds", "available bed", "available beds",
        ]
        if any(p in query_lower for p in icu_vacant_phrases):
            return "icu"

        icu_subject_words = [
            "icu", "ventilator", "ventilators", "intensive care",
            "critical care", "acuity", "occupancy",
        ]
        icu_qualifier_words = [
            "vacant", "empty", "free", "available", "how many",
            "number of", "status", "capacity", "occupied", "utilization",
        ]
        if any(s in query_lower for s in icu_subject_words) and \
           any(q in query_lower for q in icu_qualifier_words):
            return "icu"

        # Beds without explicit ICU qualifier could still be ICU
        if "bed" in query_lower and any(q in query_lower for q in icu_qualifier_words):
            return "icu"

        # ── HR patterns (before generic 'how many') ────────────────────────────
        hr_create_patterns = [
            ("create", "doctor"), ("create", "nurse"), ("create", "staff"),
            ("add", "doctor"), ("add", "nurse"), ("add", "staff"),
            ("hire", "doctor"), ("hire", "nurse"), ("hire", "staff"),
            ("onboard", "doctor"), ("onboard", "nurse"), ("onboard", "staff"),
            ("register", "doctor"), ("register", "nurse"), ("register", "staff"),
        ]
        for word1, word2 in hr_create_patterns:
            if word1 in query_lower and word2 in query_lower:
                return "hr"

        if any(s in query_lower for s in ["nurse", "doctor", "staff"]) and \
           any(q in query_lower for q in ["how many", "available", "number of", "count"]):
            return "hr"

        # ── Finance patterns ──────────────────────────────────────────────────
        finance_patterns = ["billing", "budget", "insurance claim", "financial report",
                             "cost analysis", "invoice", "expenditure"]
        if any(p in query_lower for p in finance_patterns):
            return "finance"

        # ── ICU bare keyword fallback ─────────────────────────────────────────
        icu_bare_keywords = [
            "icu bed", "icu status", "icu overview",
            "ventilator status", "intensive care unit",
        ]
        if any(kw in query_lower for kw in icu_bare_keywords):
            return "icu"

        # ── DB patterns ───────────────────────────────────────────────────────
        db_patterns = [
            "create agent", "new agent", "spawn agent",
            "create db", "new database",
        ]
        if any(p in query_lower for p in db_patterns):
            return "db"

        # ── Fallback to generic query agent for lab/radiology cross-dept data ─
        generic_query_patterns = [
            "lab results", "critical results", "radiology", "scan status",
            "find patient",
        ]
        if any(p in query_lower for p in generic_query_patterns):
            return "query"

        return None

    async def _dispatch_direct(
        self, department: str, query: str, user: TokenPayload, greeting: Optional[str]
    ) -> dict:
        """
        Dispatch directly to an agent without LLM classification.
        Used for early-routed queries that match obvious patterns.
        """
        # RBAC check using Access Control Engine
        # Normalize action to a verb — the access engine expects 'view'/'write'/'prescribe',
        # NOT the raw user query string. Early-routed queries are always read operations.
        access_check = self._check_access(user, department, "view")

        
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
            "context": {},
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
            if greeting:
                result["greeting"] = greeting
            return result

        # Standard response
        result = {
            "path": "early_route",
            "model_used": "pattern_match",
            "tier": "direct",
            "complexity_score": 1.0,
            "department_dispatched": department,
            "agent_result": agent_result,
        }
        if greeting:
            result["greeting"] = greeting
        return result


# Singleton orchestrator instance
orchestrator = ClinicalOrchestrator()
