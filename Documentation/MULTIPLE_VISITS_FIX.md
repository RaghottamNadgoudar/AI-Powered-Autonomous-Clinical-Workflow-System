# Multiple Visits Issue: Patient P-0381 Has 2 Attending Physicians

## Issue Report

**Query:** "Who is the attending physician for patient P-0381?"  
**System Response:** 
```
Found 2 result(s):
[1] attending_physician: Dr. Davis
[2] attending_physician: Dr. Patel
```

**User Question:** "Why returning 2 doctor names?"

## Root Cause Analysis

### The Database Has Multiple ER Visits

Patient P-0381 has **2 separate ER visits** in the database:

| Visit # | Patient ID | Attending Physician | Admission Date | Status |
|---------|-----------|-------------------|----------------|---------|
| Visit 1 | P-0381 | Dr. Davis | (earlier date) | Discharged? |
| Visit 2 | P-0381 | Dr. Patel | (later date) | Current? |

### Why This Happens

In a real hospital system:
- ✅ Patients can have **multiple ER visits** over time
- ✅ Each visit can have a **different attending physician**
- ✅ The database stores **all historical visits**

**Example Scenario:**
1. **First Visit (2 weeks ago):** P-0381 came to ER with chest pain → Dr. Davis treated them → Discharged
2. **Second Visit (today):** P-0381 came back with different complaint → Dr. Patel is treating them → Currently in ER

### Current System Behavior

When you ask "Who is the attending physician for patient P-0381?", the system:
1. ✅ Queries the ER table for patient_id = 'P-0381'
2. ✅ Finds **2 rows** (2 separate visits)
3. ✅ Returns **both results** (correct behavior)

**The system is working correctly** - it's showing all visits for this patient.

## The Problem

### Ambiguous Query
The query "Who is the attending physician for patient P-0381?" is ambiguous:
- Does the user want the **current** attending physician?
- Or **all historical** attending physicians?
- Or the **most recent** visit?

### User Expectation
Most users expect:
- **One answer** (the current/most recent attending physician)
- Not a list of all historical visits

## Solutions

### Solution 1: Return Most Recent Visit (RECOMMENDED)

Modify the query agent to detect "attending physician" queries and automatically return the **most recent** visit.

**Implementation:**
```python
# In query_agent.py
def _generate_sql(self, nl_query: str, user_role: str, schema_context: str):
    # Detect "attending physician" queries
    if "attending physician" in nl_query.lower() or "attending doctor" in nl_query.lower():
        # Add ORDER BY and LIMIT 1 to get most recent
        prompt = f"""
        {SQL_GENERATION_SYSTEM_PROMPT}
        
        SPECIAL RULE: For "attending physician" queries, add:
        - ORDER BY admission_datetime DESC (or admitted_at DESC)
        - LIMIT 1
        This returns the MOST RECENT visit only.
        """
```

**Result:**
```
Query: "Who is the attending physician for patient P-0381?"
Response: "The attending physician for patient P-0381 is Dr. Patel (most recent visit)."
```

### Solution 2: Clarify in Response (QUICK FIX)

Update the response formatting to explain when multiple visits exist.

**Implementation:**
```python
# In query_agent.py _format_response()
if row_count > 1 and "attending physician" in nl_query.lower():
    return (
        f"Patient {patient_id} has {row_count} ER visits:\n"
        f"- Most recent: {results[0]['attending_physician']}\n"
        f"- Previous: {results[1]['attending_physician']}\n"
        f"(Showing most recent first)"
    )
```

**Result:**
```
Query: "Who is the attending physician for patient P-0381?"
Response: "Patient P-0381 has 2 ER visits:
- Most recent: Dr. Patel
- Previous: Dr. Davis
(Showing most recent first)"
```

### Solution 3: Ask for Clarification (CONVERSATIONAL)

When multiple visits found, ask user which one they want.

**Implementation:**
```python
if row_count > 1 and "attending physician" in nl_query.lower():
    return (
        f"Patient {patient_id} has {row_count} ER visits. "
        f"The most recent attending physician is {results[0]['attending_physician']}. "
        f"Would you like to see all visits?"
    )
```

**Result:**
```
Query: "Who is the attending physician for patient P-0381?"
Response: "Patient P-0381 has 2 ER visits. The most recent attending physician is Dr. Patel. Would you like to see all visits?"
```

## Recommended Fix: Combination Approach

Implement **Solution 1 + Solution 2**:

1. **Default behavior:** Return most recent visit only
2. **If user asks for "all visits":** Return all historical visits
3. **Clarify in response:** Mention if multiple visits exist

### Implementation

<function_calls>
<invoke name="readFile">
<parameter name="path">backend/app/agents/query_agent.py