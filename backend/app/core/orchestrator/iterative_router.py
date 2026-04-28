"""
Iterative Router with Multi-Stage Validation for Production-Grade Routing.

This implements a robust routing system with:
1. Iterative prompting (ask DeepSeek R1 twice for validation)
2. Self-consistency checking (multiple samples, majority vote)
3. Confidence calibration
4. Edge case detection and handling
5. Fallback strategies
"""

import json
import logging
import re
from typing import Optional, List, Dict, Tuple
from collections import Counter

from app.core.llm.router import intent_router
from app.models.user import TokenPayload

logger = logging.getLogger(__name__)


# ── Stage 1: Initial Classification Prompt ────────────────────────────────────
STAGE1_CLASSIFICATION_PROMPT = """You are a hospital query classifier. Your ONLY job is to classify the query type.

Think through your classification in <think> tags, then output ONLY valid JSON.

CLASSIFICATION TYPES:
1. DATA_QUERY - Asking about availability, counts, status, lists
   Examples: "Is X available?", "How many Y?", "Show me Z", "What's the status?"

2. STAFF_ACTION - Creating, managing, or querying staff/employees
   Examples: "Create doctor", "Add nurse", "How many doctors?", "Hire staff"

3. PATIENT_ACTION - Patient enrollment, transfer, discharge, bed allocation
   Examples: "Enroll patient", "Transfer patient", "Discharge patient", "Allocate bed"

4. ROLE_CONFIG - Creating or modifying custom roles
   Examples: "Create physician assistant role", "Define new role"

5. CLINICAL_OPERATION - Medical procedures, treatments, clinical workflows
   Examples: "Schedule surgery", "Order medication", "Request lab test"

6. ADMIN_OPERATION - Billing, finance, reporting, administrative tasks
   Examples: "Generate billing report", "Check budget", "Create invoice"

7. SYSTEM_OPERATION - Database agents, system configuration
   Examples: "Create database agent", "Spawn new agent"

OUTPUT FORMAT (REQUIRED):
{
  "classification": "<one of the types above>",
  "confidence": <0.0 to 1.0>,
  "reasoning": "<brief explanation>",
  "keywords_detected": ["<keyword1>", "<keyword2>"],
  "ambiguity_flags": ["<flag1 if ambiguous>"]
}

Query: {query}
"""


# ── Stage 2: Department Routing Prompt ─────────────────────────────────────────
STAGE2_ROUTING_PROMPT = """You are a hospital department router. Route the query to the correct department.

Classification from Stage 1: {classification}
Confidence: {confidence}
Reasoning: {reasoning}

Think through your routing decision in <think> tags, then output ONLY valid JSON.

ROUTING RULES BY CLASSIFICATION:

DATA_QUERY → Route to the SPECIFIC department that owns that data:
  - ICU data (beds, ventilators, acuity, ward) → "icu"
  - ER data (triage, wait time, ER patients, emergency room) → "er"
  - Pharmacy data (drugs, medication, stock, expiry, formulary) → "pharmacy"
  - Surgery data (OR rooms, procedures, operating room) → "surgery"
  - Finance data (billing, budget, insurance, cost) → "finance"
  - Lab results, radiology scans → "query"
  - Staff counts, staff availability → "hr"
  - General multi-department data → "query"

STAFF_ACTION → "hr" department
  - Handles staff creation, management, availability queries
  - Even "How many doctors?" goes to HR (they query the database)

PATIENT_ACTION → "patient" department
  - Handles patient enrollment, transfer, discharge
  - Handles bed allocation TO patients (not bed status queries)

ROLE_CONFIG → "config" department
  - Handles custom role creation and configuration

CLINICAL_OPERATION → Route to specific clinical department:
  - "icu": ICU operations, critical care
  - "er": Emergency operations
  - "surgery": Surgical procedures
  - "pharmacy": Medication management
  - "radiology": Imaging and scans
  - "lab": Laboratory tests

ADMIN_OPERATION → "finance" or "admin" department

SYSTEM_OPERATION → "db" department

EDGE CASE HANDLING:
- "How many ICU beds?" → "icu" (ICU-specific data)
- "How many ER patients?" → "er" (ER-specific data)
- "Is paracetamol available?" → "pharmacy" (pharmacy-specific data)
- "How many doctors?" → "hr" (staff query)
- "Allocate bed to patient" → "patient" (patient action, not ICU)
- "Create role" → "config" (role config, not HR)
- "Transfer patient" → "patient" (patient action, not target dept)

OUTPUT FORMAT (REQUIRED):
{
  "department": "<department name>",
  "action": "<specific action>",
  "priority": "<low|medium|high|critical>",
  "confidence": <0.0 to 1.0>,
  "requires_escalation": <true|false>,
  "escalation_reason": "<reason or null>",
  "context": {},
  "plan_summary": "<one sentence>",
  "edge_case_detected": <true|false>,
  "edge_case_reasoning": "<explanation or null>"
}

Query: {query}
"""


# ── Stage 3: Validation Prompt ─────────────────────────────────────────────────
STAGE3_VALIDATION_PROMPT = """You are a routing validator. Review the routing decision and validate it.

Original Query: {query}
Classification: {classification}
Routed to Department: {department}
Confidence: {confidence}

Think through the validation in <think> tags, then output ONLY valid JSON.

VALIDATION CHECKS:
1. Does the department match the classification?
2. Are there any edge cases that were missed?
3. Is the confidence score appropriate?
4. Could this query be ambiguous?

COMMON MISTAKES TO CHECK:
- "How many X?" queries should go to appropriate department (HR for staff, query for data)
- "Allocate bed" with "patient" context should go to "patient", not "icu"
- "Create role" should go to "config", not "hr"
- "Transfer patient" should go to "patient", not the target department

OUTPUT FORMAT (REQUIRED):
{
  "is_valid": <true|false>,
  "validation_confidence": <0.0 to 1.0>,
  "issues_detected": ["<issue1>", "<issue2>"],
  "suggested_department": "<department or null>",
  "suggested_confidence": <0.0 to 1.0 or null>,
  "reasoning": "<explanation>"
}
"""


class IterativeRouter:
    """
    Production-grade router with multi-stage validation and edge case handling.
    """

    def __init__(self):
        self.router = intent_router

    async def route_with_validation(
        self,
        query: str,
        user: TokenPayload,
        enable_self_consistency: bool = True,
        num_samples: int = 3,
    ) -> Dict:
        """
        Route query with multi-stage validation.
        
        Args:
            query: User's query
            user: User context
            enable_self_consistency: If True, sample multiple times and use majority vote
            num_samples: Number of samples for self-consistency (default: 3)
        
        Returns:
            Routing decision with validation metadata
        """
        
        # Stage 1: Initial Classification
        classification_result = await self._classify_query(query)
        
        # Stage 2: Department Routing
        if enable_self_consistency and classification_result["confidence"] < 0.9:
            # Low confidence - use self-consistency
            routing_result = await self._route_with_self_consistency(
                query, classification_result, num_samples
            )
        else:
            # High confidence - single routing
            routing_result = await self._route_to_department(query, classification_result)
        
        # Stage 3: Validation
        validation_result = await self._validate_routing(
            query, classification_result, routing_result
        )
        
        # Stage 4: Apply validation corrections
        final_result = self._apply_validation(routing_result, validation_result)
        
        # Add metadata
        final_result["routing_metadata"] = {
            "classification": classification_result,
            "validation": validation_result,
            "self_consistency_used": enable_self_consistency and classification_result["confidence"] < 0.9,
            "num_samples": num_samples if enable_self_consistency else 1,
        }
        
        return final_result

    async def _classify_query(self, query: str) -> Dict:
        """Stage 1: Classify query type."""
        try:
            prompt = STAGE1_CLASSIFICATION_PROMPT.format(query=query)
            
            response = await self.router.route_query(
                query=prompt,
                force_tier="high_reasoning",
                system_prompt="You are a precise query classifier. Output only valid JSON.",
                use_structured_output=False,  # Allow reasoning tags
            )
            
            result = self._extract_json(response.content)
            
            # Validate classification
            valid_types = [
                "DATA_QUERY", "STAFF_ACTION", "PATIENT_ACTION", "ROLE_CONFIG",
                "CLINICAL_OPERATION", "ADMIN_OPERATION", "SYSTEM_OPERATION"
            ]
            if result.get("classification") not in valid_types:
                logger.warning(f"Invalid classification: {result.get('classification')}")
                result["classification"] = "DATA_QUERY"  # Safe default
                result["confidence"] = 0.5
            
            return result
            
        except Exception as e:
            logger.error(f"Classification failed: {e}")
            return {
                "classification": "DATA_QUERY",
                "confidence": 0.3,
                "reasoning": "Classification failed, using safe default",
                "keywords_detected": [],
                "ambiguity_flags": ["classification_error"]
            }

    async def _route_to_department(
        self, query: str, classification: Dict
    ) -> Dict:
        """Stage 2: Route to department based on classification."""
        try:
            prompt = STAGE2_ROUTING_PROMPT.format(
                query=query,
                classification=classification["classification"],
                confidence=classification["confidence"],
                reasoning=classification["reasoning"]
            )
            
            response = await self.router.route_query(
                query=prompt,
                force_tier="high_reasoning",
                system_prompt="You are a precise department router. Output only valid JSON.",
                use_structured_output=False,
            )
            
            result = self._extract_json(response.content)
            
            # Validate department
            valid_departments = [
                "query", "hr", "patient", "config", "icu", "er", "surgery",
                "pharmacy", "radiology", "lab", "finance", "admin", "db"
            ]
            if result.get("department") not in valid_departments:
                logger.warning(f"Invalid department: {result.get('department')}")
                result["department"] = "query"  # Safe default
                result["confidence"] = 0.5
            
            return result
            
        except Exception as e:
            logger.error(f"Routing failed: {e}")
            return {
                "department": "query",
                "action": query,
                "priority": "medium",
                "confidence": 0.3,
                "requires_escalation": False,
                "escalation_reason": None,
                "context": {},
                "plan_summary": "Routing failed, using safe default",
                "edge_case_detected": True,
                "edge_case_reasoning": f"Routing error: {str(e)}"
            }

    async def _route_with_self_consistency(
        self, query: str, classification: Dict, num_samples: int
    ) -> Dict:
        """
        Route with self-consistency: sample multiple times and use majority vote.
        This significantly improves accuracy for ambiguous queries.
        """
        logger.info(f"Using self-consistency with {num_samples} samples for query: {query[:50]}")
        
        # Sample multiple routing decisions
        samples = []
        for i in range(num_samples):
            result = await self._route_to_department(query, classification)
            samples.append(result)
        
        # Majority vote on department
        departments = [s["department"] for s in samples]
        department_counts = Counter(departments)
        majority_department, count = department_counts.most_common(1)[0]
        
        # Calculate agreement ratio
        agreement_ratio = count / num_samples
        
        # Find the sample with majority department and highest confidence
        majority_samples = [s for s in samples if s["department"] == majority_department]
        best_sample = max(majority_samples, key=lambda s: s.get("confidence", 0))
        
        # Adjust confidence based on agreement
        original_confidence = best_sample.get("confidence", 0.5)
        adjusted_confidence = original_confidence * agreement_ratio
        
        best_sample["confidence"] = adjusted_confidence
        best_sample["self_consistency_metadata"] = {
            "num_samples": num_samples,
            "agreement_ratio": agreement_ratio,
            "department_votes": dict(department_counts),
            "original_confidence": original_confidence,
        }
        
        logger.info(
            f"Self-consistency result: {majority_department} "
            f"(agreement: {agreement_ratio:.2f}, confidence: {adjusted_confidence:.2f})"
        )
        
        return best_sample

    async def _validate_routing(
        self, query: str, classification: Dict, routing: Dict
    ) -> Dict:
        """Stage 3: Validate routing decision."""
        try:
            prompt = STAGE3_VALIDATION_PROMPT.format(
                query=query,
                classification=classification["classification"],
                department=routing["department"],
                confidence=routing["confidence"]
            )
            
            response = await self.router.route_query(
                query=prompt,
                force_tier="high_reasoning",
                system_prompt="You are a routing validator. Output only valid JSON.",
                use_structured_output=False,
            )
            
            result = self._extract_json(response.content)
            return result
            
        except Exception as e:
            logger.error(f"Validation failed: {e}")
            return {
                "is_valid": True,  # Assume valid if validation fails
                "validation_confidence": 0.5,
                "issues_detected": [f"Validation error: {str(e)}"],
                "suggested_department": None,
                "suggested_confidence": None,
                "reasoning": "Validation failed, accepting original routing"
            }

    def _apply_validation(self, routing: Dict, validation: Dict) -> Dict:
        """Stage 4: Apply validation corrections."""
        
        # If validation suggests a different department with high confidence
        if (not validation["is_valid"] and 
            validation["suggested_department"] and
            validation["validation_confidence"] > 0.8):
            
            logger.warning(
                f"Validation corrected routing: {routing['department']} → "
                f"{validation['suggested_department']}"
            )
            
            routing["department"] = validation["suggested_department"]
            routing["confidence"] = validation["suggested_confidence"] or routing["confidence"]
            routing["validation_corrected"] = True
            routing["original_department"] = routing["department"]
        else:
            routing["validation_corrected"] = False
        
        # Adjust confidence based on validation
        if validation["validation_confidence"] < 0.7:
            routing["confidence"] *= 0.8  # Reduce confidence if validation is uncertain
        
        # Add validation issues to context
        if validation["issues_detected"]:
            routing["validation_issues"] = validation["issues_detected"]
        
        return routing

    def _extract_json(self, content: str) -> Dict:
        """Extract JSON from response with robust error handling."""
        try:
            # Remove reasoning tags
            content = re.sub(r'<think>.*?</think>', '', content, flags=re.DOTALL | re.IGNORECASE)
            content = re.sub(r'<reasoning>.*?</reasoning>', '', content, flags=re.DOTALL | re.IGNORECASE)
            
            # Remove markdown
            content = re.sub(r'```(?:json)?\s*', '', content)
            content = content.strip()
            
            # Extract JSON
            json_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', content, re.DOTALL)
            if json_match:
                content = json_match.group()
            
            return json.loads(content)
            
        except json.JSONDecodeError as e:
            logger.error(f"JSON extraction failed: {e}")
            logger.debug(f"Content: {content[:500]}")
            raise


# Singleton instance
iterative_router = IterativeRouter()
