# Debug Conversation Context

## Added Debug Logging

I've added comprehensive logging to trace the conversation context flow.

### Frontend Logs (Browser Console)

Open browser console (F12) and you'll see:

```
[ChatInterface] Built conversation history: [...]
[ChatInterface] Sending request with history: { query: "yes", historyLength: 1, history: [...] }
```

### Backend Logs (Terminal)

Check the backend terminal for:

```
[Orchestrate] Received conversation_history with 1 exchanges
[Orchestrate] Last exchange: {'user_message': '...', 'assistant_message': '...', 'routed_to': 'query'}
[Orchestrator] Checking follow-up with 1 history items
[Orchestrator] Query: 'yes', History: [...]
[Orchestrator] Detected follow-up query. Last message routed_to: query
[Orchestrator] Routing follow-up 'yes' to query agent
```

## How to Test

### Step 1: Restart Frontend

```bash
cd frontend
# Stop current server (Ctrl+C)
npm run dev
```

### Step 2: Clear Browser Cache

```
Ctrl+Shift+R (hard refresh)
or
Cmd+Shift+R (Mac)
```

### Step 3: Test the Flow

1. Open browser console (F12 → Console tab)
2. Send: "Who is attending physician for P-0381?"
3. Wait for response
4. Send: "yes"
5. Check console logs

### Step 4: Check Backend Logs

Look at the terminal where backend is running. You should see the orchestrator logs.

## Expected Behavior

### If Working Correctly ✅

**Browser Console:**
```
[ChatInterface] Built conversation history: [{
  user_message: "Who is attending physician for P-0381?",
  assistant_message: "Patient P-0381 has 2 visits...",
  routed_to: "query",
  timestamp: "..."
}]
[ChatInterface] Sending request with history: { query: "yes", historyLength: 1, ... }
```

**Backend Logs:**
```
[Orchestrate] Received conversation_history with 1 exchanges
[Orchestrator] Detected follow-up query. Last message routed_to: query
[Orchestrator] Routing follow-up 'yes' to query agent
```

**Response:**
```
Found 2 ER visits for patient P-0381:
[Visit 1] Dr. Davis...
[Visit 2] Dr. Patel...
```

### If Still Not Working ❌

**Check these scenarios:**

#### Scenario 1: conversation_history is empty
```
[ChatInterface] Built conversation history: []
```
**Problem:** Messages array doesn't have the previous exchange  
**Solution:** Check if messages are being added correctly

#### Scenario 2: routed_to is missing
```
[ChatInterface] Built conversation history: [{
  ...,
  routed_to: undefined  ← Problem!
}]
```
**Problem:** Meta data not being captured  
**Solution:** Check if response includes path/routed_to

#### Scenario 3: Backend not receiving history
```
[Orchestrate] No conversation_history provided
```
**Problem:** Frontend not sending it or backend not parsing it  
**Solution:** Check network tab in browser

## Troubleshooting Commands

### Check if TypeScript compiled correctly
```bash
cd frontend
npm run build
# Should complete without errors
```

### Check backend is running latest code
```bash
# Backend auto-reloads, but you can restart:
cd backend
# Stop (Ctrl+C)
uvicorn app.main:app --reload --port 8000
```

### Clear all caches
```bash
# Frontend
cd frontend
rm -rf .next
npm run dev

# Browser
# Hard refresh: Ctrl+Shift+R
```

## What to Share

If it's still not working, share:

1. **Browser console logs** (screenshot or copy/paste)
2. **Backend terminal logs** (the orchestrator logs)
3. **Network tab** - the `/orchestrate` request payload

This will help identify exactly where the conversation_history is getting lost.

---

**Next:** Restart frontend, clear browser cache, and check the console logs!
