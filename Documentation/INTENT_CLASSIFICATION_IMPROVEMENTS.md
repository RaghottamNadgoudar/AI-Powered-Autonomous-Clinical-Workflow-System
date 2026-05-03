# Intent Classification & Routing Improvements

## Problem Analysis

The current intent classification system has several issues causing incorrect routing:

### 1. **Weak Keyword-Based Classification**
- Current `router.py` uses simple keyword matching for complexity scoring
- Keywords like "create", "add", "hire" trigger high complexity, but this doesn't help with department routing
- The complexity score doesn't correlate with correct department selection

### 2. **DeepSeek R1 JSON Parsing Issues**
- DeepSeek R1 outputs reasoning in `<think>` tags that interfere with JSON extraction
- The orchestrator tries to parse JSON but often fails due to:
  - Reasoning text before/after JSON
  - Markdown code fences
  - Malformed JSON structure
- Fallback logic assigns queries to user's own department (wrong routing)

### 3. **Early Routing Bypasses LLM But Is Limited**
- `_check_early_routing()` has hardcoded patterns that work for obvious cases
- Doesn't scale to complex or ambiguous queries
- Misses edge cases and variations in phrasing

### 4. **System Prompt Is Too Long and Complex**
- 200+ line system prompt with detailed routing rules
- DeepSeek R1 may not follow all rules consistently
- Rules conflict or overlap (e.g., ICU vs Query department for bed queries)

## Recommended Improvements Using DeepSeek R1

### Strategy 1: Two-Stage Classification (RECOMMENDED)

Use DeepSeek R1's reasoning capabilities in a structured two-stage approach:

**Stage 1: Intent Classification (Fast)**
- Use a lightweight classifier (Gemini Flash or fine-tuned small model)
- Classify into broad categories: QUERY, ACTION, ADMIN, CLINICAL
- This is fast and cheap

**Stage 2: Department Routing (Reasoning)**
- Only for ACTION/CLINICAL intents, use DeepSeek R1
- Simplified prompt focused ONLY on department selection
- Structured output with strict JSON schema enforcement

### Strategy 2: Structured Output with JSON Schema

Force DeepSeek R1 to output valid JSON using OpenRouter's response_format:

```python
response = client.chat.completions.create(
    model="deepseek/deepseek-r1",
    messages=[...],
    response_format={
        "type": "json_schema",
        "json_schema": {
            "name": "department_routing",
            "strict": True,
            "schema": {
                "type": "object",
                "properties": {
                    "department": {"type": "string", "enum": ["icu", "er", "surgery", "pharmacy", "hr", "finance", "query", "patient", "config", "db"]},
                    "action": {"type": "string"},
                    "priority": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1}
                },
                "required": ["department", "action", "priority", "confidence"],
                "additionalProperties": False
            }
        }
    }
)
```

This ensures DeepSeek R1 MUST output valid JSON matching the schema.

### Strategy 3: Simplified Routing Prompt

Break the massive system prompt into focused, decision-tree style prompts:

```
Step 1: Is this a data query or an action?
- Data query → "query" department
- Action → continue to Step 2

Step 2: What type of action?
- Staff management (create/add/hire staff) → "hr"
- Patient management (enroll/transfer/discharge) → "patient"
- Role creation → "config"
- Clinical operation → Step 3

Step 3: Which clinical department?
- Bed/ventilator → "icu"
- Emergency → "er"
- Medication → "pharmacy"
- Surgery → "surgery"
```

### Strategy 4: Few-Shot Examples

Add 10-15 high-quality examples to the prompt showing correct routing:

```python
ROUTING_EXAMPLES = [
    {
        "query": "Is paracetamol available?",
        "department": "query",
        "reasoning": "Asking about data availability"
    },
    {
        "query": "Create doctor Saif",
        "department": "hr",
        "reasoning": "Creating staff member"
    },
    {
        "query": "How many ICU beds are free?",
        "department": "query",
        "reasoning": "Querying bed count data"
    },
    {
        "query": "Enroll new patient John Doe",
        "department": "patient",
        "reasoning": "Patient enrollment action"
    },
    {
        "query": "Transfer patient to ICU",
        "department": "patient",
        "reasoning": "Patient transfer action"
    },
    {
        "query": "Create a physician assistant role",
        "department": "config",
        "reasoning": "Creating custom role"
    },
    {
        "query": "Allocate ICU bed to patient",
        "department": "patient",
        "reasoning": "Bed allocation is patient management"
    },
    {
        "query": "Check ventilator availability",
        "department": "query",
        "reasoning": "Querying equipment availability"
    },
    {
        "query": "Show me critical lab results",
        "department": "query",
        "reasoning": "Retrieving lab data"
    },
    {
        "query": "Schedule surgery for patient",
        "department": "surgery",
        "reasoning": "Surgery scheduling action"
    }
]
```

### Strategy 5: Confidence-Based Fallback

Have DeepSeek R1 output a confidence score (0-1) with each routing decision:

```python
if plan["confidence"] < 0.7:
    # Low confidence - use rule-based fallback or ask user for clarification
    return {
        "status": "clarification_needed",
        "message": f"I'm not sure if this should go to {plan['department']}. Did you mean to:",
        "options": [
            {"department": "query", "label": "Check data/availability"},
            {"department": "patient", "label": "Manage patient records"},
            {"department": "hr", "label": "Manage staff"}
        ]
    }
```

### Strategy 6: Separate Reasoning from Output

Use DeepSeek R1's `<think>` tags explicitly:

```python
ROUTING_PROMPT = """
First, think through the routing decision in <think> tags:
- What is the user trying to do?
- Is this a query or an action?
- Which department handles this?

Then output ONLY the JSON result (no markdown, no explanation):
{"department": "...", "action": "...", "priority": "...", "confidence": 0.95}
"""
```

Then strip `<think>` tags before JSON parsing:

```python
# More robust stripping
content = response.content
# Remove think tags and everything inside
content = re.sub(r'<think>.*?</think>', '', content, flags=re.DOTALL | re.IGNORECASE)
# Remove markdown fences
content = re.sub(r'```(?:json)?\s*', '', content)
# Extract first valid JSON object
json_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', content)
if json_match:
    plan = json.loads(json_match.group())
```

### Strategy 7: Hybrid Approach (BEST)

Combine multiple strategies:

1. **Fast Pattern Matching** (0ms, free)
   - Check `_check_early_routing()` for obvious patterns
   - Handles 60-70% of queries instantly

2. **Intent Classification** (50-100ms, cheap)
   - Use Gemini Flash to classify: QUERY vs ACTION vs ADMIN
   - Confidence score included

3. **DeepSeek R1 Routing** (500-2000ms, expensive)
   - Only for ACTION/ADMIN with confidence < 0.9
   - Structured JSON output with schema enforcement
   - Few-shot examples in prompt
   - Confidence-based fallback

4. **Validation Layer**
   - Verify routing makes sense given user's role/department
   - Check if user has access to target department
   - Fallback to safe default if routing seems wrong

## Implementation Priority

### Phase 1: Quick Wins (1-2 hours)
1. ✅ Add JSON schema enforcement to DeepSeek R1 calls
2. ✅ Improve `<think>` tag stripping and JSON extraction
3. ✅ Add confidence scores to routing decisions
4. ✅ Expand `_check_early_routing()` patterns

### Phase 2: Prompt Engineering (2-3 hours)
1. ✅ Simplify orchestrator system prompt
2. ✅ Add few-shot examples
3. ✅ Create decision-tree style routing logic
4. ✅ Test with 50+ real queries

### Phase 3: Architecture (4-6 hours)
1. ⬜ Implement two-stage classification
2. ⬜ Add confidence-based fallback
3. ⬜ Create validation layer
4. ⬜ Add user clarification flow

### Phase 4: Optimization (ongoing)
1. ⬜ Fine-tune small model for intent classification
2. ⬜ Cache common query patterns
3. ⬜ A/B test different prompts
4. ⬜ Monitor routing accuracy metrics

## Expected Improvements

With these changes:
- **Routing accuracy**: 60% → 95%+
- **Latency**: 2-3s → 0.5-1s (with caching)
- **Cost**: 30% reduction (fewer DeepSeek R1 calls)
- **User experience**: Fewer wrong department errors, faster responses

## Testing Strategy

Create a test suite with 100+ queries covering:
- ✅ Data queries (should route to "query")
- ✅ Staff management (should route to "hr")
- ✅ Patient management (should route to "patient")
- ✅ Role creation (should route to "config")
- ✅ Clinical operations (should route to correct dept)
- ✅ Ambiguous queries (should ask for clarification)
- ✅ Edge cases and variations

Run tests before/after each change to measure improvement.
