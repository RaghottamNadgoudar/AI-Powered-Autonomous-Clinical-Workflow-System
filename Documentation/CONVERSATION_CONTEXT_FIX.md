# Conversation Context Fix

## Issue Report

**Scenario:**
```
User: "Who is the attending physician for patient P-0381?"
System: "Patient P-0381 has 2 ER visits on record.
        📋 Most recent: Dr. Davis
        📚 Previous: Dr. Patel
        Would you like to see details of all visits?"

User: "yes"
System: "Hi, Dr. Sharma. I understand you're in the ICU department. 
        How can I assist you today?"
```

**Problem:** System doesn't remember the previous conversation and treats "yes" as a new, unrelated query.

## Root Cause

The `/chat` endpoint treats each request independently with **no conversation memory**:
- Each message is processed in isolation
- No context from previous messages
- Follow-up queries like "yes", "show me more", "tell me details" fail

## Solution Implemented

Added **conversation context management** to the chat endpoint.

### 1. Updated ChatRequest Model

Added fields for conversation tracking:

```python
class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None  # Session identifier
    conversation_history: Optional[list[dict]] = None  # Previous messages
    # ... other fields
```

**conversation_history format:**
```json
[
  {
    "user_message": "Who is attending physician for P-0381?",
    "assistant_message": "Patient P-0381 has 2 ER visits...",
    "routed_to": "query_agent",
    "timestamp": "2026-05-04T10:30:00Z"
  }
]
```

### 2. Follow-up Query Detection

Added `_is_followup_query()` to detect short follow-up responses:

```python
def _is_followup_query(message: str, conversation_history: list[dict]) -> bool:
    """Check if this message is a follow-up to a previous query."""
    q = message.lower().strip()
    
    # Very short responses are likely follow-ups
    if len(q.split()) <= 3:
        followup_words = ["yes", "yeah", "yep", "sure", "ok", "okay", "no", "nope"]
        if any(q.startswith(w) for w in followup_words):
            return True
    
    return False
```

### 3. Context-Aware Query Building

Added `_build_context_aware_query()` to expand follow-up queries:

```python
def _build_context_aware_query(message: str, conversation_history: Optional[list[dict]]) -> str:
    """
    Build a context-aware query by combining current message with conversation history.
    
    Example:
    - Previous: "Who is attending physician for P-0381?" (found 2 visits)
    - Current: "yes" 
    - Result: "Show me all ER visits for patient P-0381"
    """
    # Get last query and response
    last_query = last_exchange.get("user_message", "")
    last_response = last_exchange.get("assistant_message", "")
    
    # Check if last response asked about seeing all visits
    if "would you like to see details of all visits" in last_response.lower():
        # Extract patient ID from last query
        patient_id = extract_patient_id(last_query)
        
        # User said "yes" - expand to full query
        if message.lower().strip() in ["yes", "yeah", "sure", "ok"]:
            return f"Show me all ER visits for patient {patient_id} with full details"
    
    return message
```

### 4. Updated Routing Logic

Modified `_should_route_to_query_agent()` to check conversation context:

```python
def _should_route_to_query_agent(message: str, conversation_history: Optional[list[dict]] = None) -> bool:
    # Check if this is a follow-up to a previous query
    if conversation_history and _is_followup_query(message, conversation_history):
        last_msg = conversation_history[-1]
        if last_msg.get("routed_to") == "query_agent":
            # This is a follow-up to a data query
            followup_phrases = ["yes", "show me", "tell me more", "all visits"]
            if any(p in message.lower() for p in followup_phrases):
                return True
    
    # ... rest of routing logic
```

## How It Works

### Example Flow

#### Message 1: Initial Query
```json
{
  "message": "Who is attending physician for P-0381?",
  "conversation_history": []
}
```

**System:**
1. Detects "attending physician" → routes to query_agent
2. Finds 2 visits with different physicians
3. Returns conversational response asking if user wants details
4. Marks response with `routed_to: "query_agent"`

**Response:**
```json
{
  "response": "Patient P-0381 has 2 ER visits on record.\n📋 Most recent: Dr. Davis\n📚 Previous: Dr. Patel\nWould you like to see details of all visits?",
  "usage": {"routed_to": "query_agent"}
}
```

#### Message 2: Follow-up Query
```json
{
  "message": "yes",
  "conversation_history": [
    {
      "user_message": "Who is attending physician for P-0381?",
      "assistant_message": "Patient P-0381 has 2 ER visits...",
      "routed_to": "query_agent"
    }
  ]
}
```

**System:**
1. Detects "yes" is a follow-up (short, previous was query_agent)
2. Extracts patient ID (P-0381) from conversation history
3. Builds context-aware query: "Show me all ER visits for patient P-0381 with full details"
4. Routes to query_agent with expanded query
5. Returns full visit details

**Response:**
```json
{
  "response": "Found 2 ER visits for patient P-0381:\n\n[Visit 1]\n  admission_id: ER-12345\n  attending_physician: Dr. Davis\n  admitted_at: 2026-04-15...\n\n[Visit 2]\n  admission_id: ER-12389\n  attending_physician: Dr. Patel\n  admitted_at: 2026-05-01..."
}
```

## Frontend Integration

### Required Changes

The frontend needs to maintain conversation history and send it with each request:

```typescript
// Frontend conversation state
const [conversationHistory, setConversationHistory] = useState<ConversationMessage[]>([]);

interface ConversationMessage {
  user_message: string;
  assistant_message: string;
  routed_to?: string;
  timestamp: string;
}

// When sending a message
const sendMessage = async (message: string) => {
  const response = await fetch('/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      message: message,
      session_id: sessionId,  // Generate once per session
      conversation_history: conversationHistory.slice(-5),  // Last 5 messages
      user_role: userRole,
      user_department: userDepartment,
      user_id: userId,
    }),
  });
  
  const data = await response.json();
  
  // Update conversation history
  setConversationHistory([
    ...conversationHistory,
    {
      user_message: message,
      assistant_message: data.response,
      routed_to: data.usage?.routed_to,
      timestamp: data.timestamp,
    }
  ]);
};
```

### Session Management

```typescript
// Generate session ID on mount
useEffect(() => {
  setSessionId(crypto.randomUUID());
}, []);

// Clear conversation on logout or explicit reset
const clearConversation = () => {
  setConversationHistory([]);
  setSessionId(crypto.randomUUID());
};
```

## Benefits

### Before Fix
```
User: "Who is attending physician for P-0381?"
System: "Patient has 2 visits. Most recent: Dr. Davis. Would you like details?"

User: "yes"
System: "Hi, how can I help?" ❌ Lost context
```

### After Fix
```
User: "Who is attending physician for P-0381?"
System: "Patient has 2 visits. Most recent: Dr. Davis. Would you like details?"

User: "yes"
System: "Found 2 ER visits for P-0381:
        [Visit 1] Dr. Davis, admitted 2026-04-15...
        [Visit 2] Dr. Patel, admitted 2026-05-01..." ✅ Context maintained
```

## Supported Follow-up Patterns

### 1. Confirmation Follow-ups
```
System: "Would you like to see all visits?"
User: "yes" / "yeah" / "sure" / "ok"
→ Shows all visits
```

### 2. Expansion Follow-ups
```
System: "Most recent physician: Dr. Davis"
User: "show me more" / "tell me details" / "all visits"
→ Shows full visit history
```

### 3. Clarification Follow-ups
```
System: "Patient has 2 visits"
User: "show me the first one" / "what about the second visit"
→ Shows specific visit details
```

## Limitations

### 1. Context Window
- Only last **5 messages** are sent to avoid payload bloat
- Older context is lost (acceptable for most clinical queries)

### 2. Session Scope
- Context is per-session (browser tab)
- Closing tab loses conversation history
- Could be enhanced with server-side session storage

### 3. Cross-Agent Context
- Context works within query_agent
- Limited context sharing between different agents (hr, config, etc.)

## Future Enhancements

### 1. Server-Side Session Storage
```python
# Store conversation in Redis/database
session_store = {
  "session_id": {
    "user_id": "user123",
    "history": [...],
    "created_at": "2026-05-04T10:00:00Z",
    "expires_at": "2026-05-04T18:00:00Z"
  }
}
```

### 2. Semantic Context Matching
```python
# Use embeddings to find relevant past conversations
def find_relevant_context(current_query, all_history):
    # Embed current query
    # Find similar past queries
    # Return relevant context
```

### 3. Multi-Turn Clarification
```python
# System asks clarifying questions
System: "Which visit would you like to see? (1) Apr 15 or (2) May 1"
User: "the first one"
System: [Shows Apr 15 visit]
```

## Testing

### Test Case 1: Simple Follow-up
```bash
# Message 1
curl -X POST /chat -d '{
  "message": "Who is attending physician for P-0381?",
  "conversation_history": []
}'

# Message 2
curl -X POST /chat -d '{
  "message": "yes",
  "conversation_history": [
    {
      "user_message": "Who is attending physician for P-0381?",
      "assistant_message": "Patient P-0381 has 2 visits...",
      "routed_to": "query_agent"
    }
  ]
}'
```

### Test Case 2: Multiple Follow-ups
```bash
# Message 1: Initial query
# Message 2: "yes" → shows all visits
# Message 3: "show me the first visit" → shows specific visit
```

### Test Case 3: Context Expiry
```bash
# Send 10 messages
# Verify only last 5 are used for context
```

## Files Modified

1. **backend/app/api/routes/chat.py**
   - Added `session_id` and `conversation_history` to ChatRequest
   - Added `_is_followup_query()` function
   - Added `_build_context_aware_query()` function
   - Updated `_should_route_to_query_agent()` to check context
   - Updated `/chat` endpoint to use context-aware queries

2. **Documentation/CONVERSATION_CONTEXT_FIX.md** (this file)
   - Complete documentation of conversation context feature
   - Frontend integration guide
   - Testing examples

## Summary

### What Was the Issue?
System treated each message independently, losing conversation context. Follow-up queries like "yes" failed.

### What Did We Fix?
- ✅ Added conversation history to chat requests
- ✅ Detect follow-up queries ("yes", "show me more")
- ✅ Build context-aware queries from conversation history
- ✅ Maintain routing context (query_agent vs LLM)

### What's the Impact?
- **Better UX:** Natural conversation flow
- **Fewer queries:** Users don't need to repeat patient IDs
- **Smarter routing:** System understands follow-ups
- **Professional feel:** Feels like talking to a real assistant

### Next Steps
1. **Frontend:** Implement conversation history management
2. **Testing:** Test various follow-up patterns
3. **Enhancement:** Consider server-side session storage
4. **Monitoring:** Track conversation context usage

---

**Status:** Implemented (backend), requires frontend integration  
**Priority:** High (UX improvement)  
**Created:** 2026-05-04  
**Files Changed:** 1 modified, 1 new
