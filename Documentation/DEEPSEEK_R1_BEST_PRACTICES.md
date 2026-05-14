# DeepSeek R1 Best Practices for Intent Classification

## Overview

DeepSeek R1 is a powerful reasoning model that excels at complex decision-making tasks. However, it requires specific techniques to get reliable, structured output for intent classification and routing.

## Key Characteristics of DeepSeek R1

### Strengths
- **Deep Reasoning**: Excellent at multi-step logical reasoning
- **Context Understanding**: Understands complex, ambiguous queries
- **Few-Shot Learning**: Learns quickly from examples
- **Chain-of-Thought**: Naturally explains its reasoning

### Challenges
- **Verbose Output**: Often includes reasoning text with JSON
- **Reasoning Tags**: Uses `<think>` tags that interfere with parsing
- **Inconsistent Format**: May add markdown, explanations, or extra text
- **Slower**: Takes 1-3 seconds vs 100-300ms for simpler models

## Best Practices

### 1. Use Structured Output with JSON Schema ✅

**Why:** Forces the model to output valid JSON matching your schema.

**How:**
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
                    "department": {
                        "type": "string",
                        "enum": ["icu", "er", "surgery", "pharmacy", "hr", "query", "patient", "config"]
                    },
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

**Benefits:**
- Guaranteed valid JSON
- No parsing errors
- Faster (no retry logic needed)
- Consistent output format

### 2. Embrace Reasoning Tags

**Why:** DeepSeek R1 naturally uses `<think>` tags for reasoning. Don't fight it - use it!

**How:**
```python
# In your prompt
PROMPT = """
Think through your decision in <think> tags, then output ONLY the JSON result.

<think>
- What is the user trying to do?
- Is this a query or an action?
- Which department handles this?
</think>

{"department": "...", "action": "...", ...}
"""

# In your parsing code
content = response.content
# Remove think tags and everything inside
content = re.sub(r'<think>.*?</think>', '', content, flags=re.DOTALL | re.IGNORECASE)
# Now parse JSON
plan = json.loads(content)
```

**Benefits:**
- Model performs better with explicit reasoning step
- Easier to debug (you can see the reasoning)
- More accurate decisions

### 3. Use Few-Shot Examples (10-15 examples)

**Why:** DeepSeek R1 learns patterns quickly from examples.

**How:**
```python
PROMPT = """
You are a routing agent. Here are examples:

Query: "Is paracetamol available?"
<think>User is asking about drug availability - this is a data query</think>
{"department": "query", "action": "Check paracetamol availability", "priority": "low", "confidence": 0.95}

Query: "Create doctor Saif"
<think>User wants to create a staff member (doctor) - this is HR management</think>
{"department": "hr", "action": "Create doctor named Saif", "priority": "medium", "confidence": 0.98}

Query: "Enroll new patient John Doe"
<think>User wants to enroll/register a patient - this is patient management</think>
{"department": "patient", "action": "Enroll patient John Doe", "priority": "medium", "confidence": 0.97}

Now route this query: {user_query}
"""
```

**Tips:**
- Include 10-15 diverse examples
- Cover edge cases and ambiguous queries
- Show correct reasoning in `<think>` tags
- Include confidence scores in examples

### 4. Structure Prompts as Decision Trees

**Why:** Clear structure helps the model follow your logic.

**How:**
```python
PROMPT = """
ROUTING DECISION TREE:

1. Is this asking about DATA (availability, counts, status)?
   → department: "query"
   Examples: "Is X available?", "How many Y?", "Show me Z"

2. Is this CREATING/MANAGING STAFF?
   → department: "hr"
   Examples: "Create doctor", "Add nurse", "How many doctors?"

3. Is this PATIENT MANAGEMENT?
   → department: "patient"
   Examples: "Enroll patient", "Transfer patient", "Discharge patient"

4. Is this a CLINICAL OPERATION?
   → Route to specific clinical department
"""
```

**Benefits:**
- Easier for model to follow
- Reduces ambiguity
- Faster decision-making
- More consistent results

### 5. Add Confidence Scores

**Why:** Helps identify ambiguous queries that need clarification.

**How:**
```python
# In your schema
"confidence": {
    "type": "number",
    "minimum": 0,
    "maximum": 1,
    "description": "Confidence in routing decision (0.0-1.0)"
}

# In your code
if plan["confidence"] < 0.7:
    # Low confidence - ask user for clarification
    return {
        "status": "clarification_needed",
        "message": f"I'm not sure if this should go to {plan['department']}. Did you mean:",
        "options": [
            {"department": "query", "label": "Check data/availability"},
            {"department": "patient", "label": "Manage patient records"},
            {"department": "hr", "label": "Manage staff"}
        ]
    }
```

**Benefits:**
- Visibility into routing quality
- Ability to trigger clarification flow
- Better user experience for ambiguous queries
- Monitoring and debugging

### 6. Implement Robust JSON Extraction

**Why:** Even with structured output, sometimes you need fallback parsing.

**How:**
```python
def extract_json_from_response(content: str) -> dict:
    """Extract JSON from DeepSeek R1 response with multiple fallback strategies."""
    
    # Step 1: Remove reasoning tags
    content = re.sub(r'<think>.*?</think>', '', content, flags=re.DOTALL | re.IGNORECASE)
    content = re.sub(r'<reasoning>.*?</reasoning>', '', content, flags=re.DOTALL | re.IGNORECASE)
    
    # Step 2: Remove markdown code fences
    content = re.sub(r'```(?:json)?\s*', '', content)
    content = content.strip()
    
    # Step 3: Extract JSON object (handles text before/after)
    json_match = re.search(r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}', content, re.DOTALL)
    if json_match:
        content = json_match.group()
    else:
        # Fallback: find first { and last }
        start_idx = content.find("{")
        end_idx = content.rfind("}")
        if start_idx != -1 and end_idx != -1:
            content = content[start_idx:end_idx+1]
    
    # Step 4: Parse JSON
    try:
        return json.loads(content)
    except json.JSONDecodeError as e:
        logger.error(f"JSON parsing failed: {e}")
        logger.debug(f"Content: {content[:500]}")
        raise
```

**Benefits:**
- Handles various output formats
- Robust to model changes
- Clear error messages
- Easy to debug

### 7. Use Temperature = 0.1 for Routing

**Why:** Routing decisions should be deterministic and consistent.

**How:**
```python
response = client.chat.completions.create(
    model="deepseek/deepseek-r1",
    messages=[...],
    temperature=0.1,  # Low temperature for consistent routing
    max_tokens=512,   # Limit output length
)
```

**Benefits:**
- Consistent routing for same query
- Faster inference
- Lower cost (fewer tokens)

### 8. Implement Fast Path for Simple Queries

**Why:** DeepSeek R1 is expensive and slow. Use it only when needed.

**How:**
```python
def route_query(query: str):
    # Fast path: pattern matching (0ms, free)
    early_route = check_early_routing(query)
    if early_route:
        return early_route
    
    # Medium path: lightweight classifier (50-100ms, cheap)
    intent = classify_intent(query)  # Gemini Flash
    if intent.confidence > 0.9:
        return intent.department
    
    # Slow path: DeepSeek R1 reasoning (1-3s, expensive)
    return deepseek_route(query)
```

**Benefits:**
- 70% of queries use fast path (0.1s)
- 20% use medium path (0.3s)
- 10% use slow path (2s)
- 30% cost reduction

### 9. Monitor and Log Routing Decisions

**Why:** Continuous improvement requires visibility.

**How:**
```python
# Log every routing decision
logger.info(
    f"Routing decision: query='{query[:50]}' → department='{department}' "
    f"confidence={confidence:.2f} latency={latency_ms}ms"
)

# Log low-confidence routing
if confidence < 0.7:
    logger.warning(
        f"Low confidence routing ({confidence:.2f}): "
        f"query='{query[:50]}' → department='{department}'"
    )

# Store in database for analysis
db.insert("routing_decisions", {
    "query": query,
    "department": department,
    "confidence": confidence,
    "latency_ms": latency_ms,
    "timestamp": datetime.now()
})
```

**Benefits:**
- Identify patterns in routing errors
- Track accuracy over time
- Find edge cases to add to training
- Optimize prompts based on data

### 10. Test Extensively with Edge Cases

**Why:** Routing errors compound - one wrong routing = wrong response.

**How:**
```python
# Create comprehensive test suite
test_cases = [
    # Clear cases
    ("Is paracetamol available?", "query"),
    ("Create doctor Saif", "hr"),
    ("Enroll patient John", "patient"),
    
    # Edge cases
    ("How many doctors available?", "hr"),  # Not "query"
    ("Allocate bed to patient", "patient"),  # Not "icu"
    ("Create physician assistant role", "config"),  # Not "hr"
    
    # Ambiguous cases
    ("Check bed availability", "icu"),  # Could be "query"
    ("Transfer patient to ICU", "patient"),  # Not "icu"
]

for query, expected_dept in test_cases:
    result = route_query(query)
    assert result == expected_dept, f"Failed: {query} → {result} (expected {expected_dept})"
```

**Benefits:**
- Catch regressions early
- Document expected behavior
- Build confidence in system
- Enable safe refactoring

## Common Pitfalls to Avoid

### ❌ Don't: Rely on Unstructured Output
```python
# BAD: Hope the model outputs clean JSON
response = client.chat("Route this query: ...")
plan = json.loads(response.content)  # Will fail often
```

### ✅ Do: Use Structured Output
```python
# GOOD: Enforce JSON schema
response = client.chat(..., response_format={"type": "json_schema", ...})
plan = json.loads(response.content)  # Guaranteed valid
```

### ❌ Don't: Use DeepSeek R1 for Everything
```python
# BAD: Expensive and slow for simple queries
for query in all_queries:
    route = deepseek_route(query)  # $$$
```

### ✅ Do: Implement Fast Path
```python
# GOOD: Use DeepSeek R1 only when needed
for query in all_queries:
    route = check_early_routing(query) or deepseek_route(query)
```

### ❌ Don't: Ignore Confidence Scores
```python
# BAD: Blindly trust routing decision
route = deepseek_route(query)
dispatch_to_agent(route["department"])
```

### ✅ Do: Handle Low Confidence
```python
# GOOD: Ask for clarification when uncertain
route = deepseek_route(query)
if route["confidence"] < 0.7:
    return ask_user_for_clarification(route)
dispatch_to_agent(route["department"])
```

### ❌ Don't: Use Long, Complex Prompts
```python
# BAD: 500-line prompt with every possible rule
PROMPT = """
You are a routing agent. Here are 100 rules:
1. If the query mentions X, route to Y
2. Unless it also mentions Z, then route to W
3. But if the user is a doctor, route to V
... (497 more rules)
"""
```

### ✅ Do: Use Decision Trees + Few-Shot
```python
# GOOD: Clear structure + examples
PROMPT = """
DECISION TREE:
1. Data query? → "query"
2. Staff management? → "hr"
3. Patient management? → "patient"

EXAMPLES:
Query: "Is X available?" → {"department": "query", ...}
Query: "Create doctor Y" → {"department": "hr", ...}
"""
```

## Performance Optimization

### Latency Optimization
1. **Use Fast Path**: Pattern matching for 70% of queries (0.1s)
2. **Cache Common Queries**: Store routing for frequent queries
3. **Parallel Requests**: Route multiple queries concurrently
4. **Reduce Max Tokens**: Limit output to 512 tokens

### Cost Optimization
1. **Early Routing**: Avoid DeepSeek R1 for simple queries
2. **Batch Requests**: Route multiple queries in one call
3. **Use Cheaper Models**: Gemini Flash for intent classification
4. **Monitor Usage**: Track cost per query and optimize

### Accuracy Optimization
1. **Add Few-Shot Examples**: 10-15 diverse examples
2. **Test Edge Cases**: Comprehensive test suite
3. **Monitor Confidence**: Log low-confidence routing
4. **Iterate on Prompts**: A/B test different prompts

## Conclusion

DeepSeek R1 is a powerful tool for intent classification when used correctly. The key is to:

1. ✅ Use structured output with JSON schema
2. ✅ Embrace reasoning tags (`<think>`)
3. ✅ Provide 10-15 few-shot examples
4. ✅ Structure prompts as decision trees
5. ✅ Add confidence scores
6. ✅ Implement robust JSON extraction
7. ✅ Use low temperature (0.1)
8. ✅ Implement fast path for simple queries
9. ✅ Monitor and log routing decisions
10. ✅ Test extensively with edge cases

Follow these best practices and you'll achieve 90%+ routing accuracy with reasonable latency and cost.
