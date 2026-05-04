#!/bin/bash
# Quick routing verification test - 10 queries to verify dynamic routing and query agent

BASE="http://localhost:8000/api"

echo "============================================"
echo "  ROUTING & QUERY AGENT VERIFICATION"
echo "  10 Test Queries"
echo "============================================"
echo ""

# Login as nurse
echo "Logging in as Nurse..."
NURSE_R=$(curl -s -X POST "$BASE/auth/login" -H "Content-Type: application/json" -d '{"email":"nurse@hospital.com","password":"Nurse@1234"}')
NURSE_TOKEN=$(echo "$NURSE_R" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('access_token',''))" 2>/dev/null)

# Login as doctor
echo "Logging in as Doctor..."
DOCTOR_R=$(curl -s -X POST "$BASE/auth/login" -H "Content-Type: application/json" -d '{"email":"doctor@hospital.com","password":"Doctor@1234"}')
DOCTOR_TOKEN=$(echo "$DOCTOR_R" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('access_token',''))" 2>/dev/null)

echo "✅ Users logged in"
echo ""

test_query() {
  local num="$1"
  local query="$2"
  local token="$3"
  local expected_dept="$4"
  
  echo "=========================================="
  echo "TEST $num: $query"
  echo "Expected Department: $expected_dept"
  echo "=========================================="
  
  response=$(curl -s -X POST "$BASE/orchestrate" \
    -H "Authorization: Bearer $token" \
    -H "Content-Type: application/json" \
    -d "{\"query\":\"$query\"}")
  
  # Extract routing info
  path=$(echo "$response" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('path', 'N/A'))" 2>/dev/null || echo "ERROR")
  dept=$(echo "$response" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('department_dispatched', 'N/A'))" 2>/dev/null || echo "ERROR")
  status=$(echo "$response" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('status', d.get('agent_result', {}).get('status', 'N/A')))" 2>/dev/null || echo "ERROR")
  
  echo "✓ Path: $path"
  echo "✓ Department: $dept"
  echo "✓ Status: $status"
  
  # Check if routing is correct
  if [ "$dept" = "$expected_dept" ]; then
    echo "✅ PASS: Routed to correct department"
  else
    echo "❌ FAIL: Expected $expected_dept, got $dept"
  fi
  
  # Show first 200 chars of response
  message=$(echo "$response" | python3 -c "import sys,json; d=json.load(sys.stdin); msg=d.get('message', d.get('response', d.get('agent_result', {}).get('message', 'N/A'))); print(str(msg)[:200] if msg else 'N/A')" 2>/dev/null || echo "ERROR")
  echo "✓ Message: $message"
  echo ""
}

# ============================================
# TEST QUERIES
# ============================================

# Test 1: ICU bed query (should route to query agent)
test_query 1 "How many ICU beds are available?" "$NURSE_TOKEN" "query"

# Test 2: ER patient query (should route to query agent)
test_query 2 "Show me all ER patients" "$DOCTOR_TOKEN" "query"

# Test 3: Pharmacy inventory (should route to query agent)
test_query 3 "List all drugs in pharmacy" "$NURSE_TOKEN" "query"

# Test 4: Specific patient lookup (should route to query agent)
test_query 4 "Who is the attending physician for patient P-0446?" "$DOCTOR_TOKEN" "query"

# Test 5: Record ID lookup (should route to query agent)
test_query 5 "Get details for ER-00003" "$NURSE_TOKEN" "query"

# Test 6: Count query (should route to query agent)
test_query 6 "How many patients in ICU?" "$DOCTOR_TOKEN" "query"

# Test 7: Status query (should route to query agent)
test_query 7 "What is the status of ICU bed ICU-BED-013?" "$NURSE_TOKEN" "query"

# Test 8: Availability query (should route to query agent)
test_query 8 "Show me available ventilators" "$DOCTOR_TOKEN" "query"

# Test 9: Staff creation (should route to HR agent)
test_query 9 "Add new doctor named John Smith" "$DOCTOR_TOKEN" "hr"

# Test 10: Off-topic query (should handle gracefully)
test_query 10 "What is the weather today?" "$NURSE_TOKEN" "N/A"

echo "============================================"
echo "  VERIFICATION COMPLETE"
echo "============================================"
echo ""
echo "Expected Results:"
echo "  - Tests 1-8: Should route to 'query' department"
echo "  - Test 9: Should route to 'hr' department (but RBAC blocks doctor)"
echo "  - Test 10: Should handle gracefully with user-friendly message"
echo ""
echo "Key Points to Verify:"
echo "  ✓ All data queries route to 'query' agent"
echo "  ✓ No hardcoded department routing"
echo "  ✓ RBAC enforced dynamically"
echo "  ✓ User-friendly error messages"
echo "  ✓ No 'ESCALATE_TO_HIGH_REASONING' messages"
echo ""
