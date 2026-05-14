#!/bin/bash
# Comprehensive test suite: 70 queries with spelling mistakes, wrong queries, valid queries
# Output saved to output.txt

BASE="http://localhost:8000/api"
OUTPUT_FILE="output.txt"

# Clear output file
> "$OUTPUT_FILE"

log() {
  echo "$1" | tee -a "$OUTPUT_FILE"
}

test_query() {
  local num="$1"
  local role="$2"
  local token="$3"
  local query="$4"
  local category="$5"
  
  log ""
  log "=========================================="
  log "TEST $num: $category"
  log "Query: $query"
  log "Role: $role"
  log "=========================================="
  
  response=$(curl -s -X POST "$BASE/orchestrate" \
    -H "Authorization: Bearer $token" \
    -H "Content-Type: application/json" \
    -d "{\"query\":\"$query\"}")
  
  # Extract key fields
  path=$(echo "$response" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('path', 'N/A'))" 2>/dev/null || echo "ERROR")
  dept=$(echo "$response" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('department_dispatched', 'N/A'))" 2>/dev/null || echo "ERROR")
  status=$(echo "$response" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('status', d.get('agent_result', {}).get('status', 'N/A')))" 2>/dev/null || echo "ERROR")
  message=$(echo "$response" | python3 -c "import sys,json; d=json.load(sys.stdin); msg=d.get('message', d.get('response', d.get('agent_result', {}).get('message', d.get('error', 'N/A')))); print(msg[:200] if isinstance(msg, str) else str(msg)[:200])" 2>/dev/null || echo "ERROR")
  
  log "Path: $path"
  log "Department: $dept"
  log "Status: $status"
  log "Message: $message"
  
  # Log full response for debugging
  log "Full Response (first 500 chars):"
  echo "$response" | head -c 500 | tee -a "$OUTPUT_FILE"
  log ""
}

log "============================================"
log "  70 QUERY COMPREHENSIVE TEST SUITE"
log "  Testing: Spelling mistakes, wrong queries,"
log "  valid queries, edge cases, RBAC, routing"
log "============================================"
log "Start time: $(date)"
log ""

# Login users
log "Logging in users..."
BOARD_R=$(curl -s -X POST "$BASE/auth/login" -H "Content-Type: application/json" -d '{"email":"board@hospital.com","password":"Board@1234"}')
BOARD_TOKEN=$(echo "$BOARD_R" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('access_token',''))" 2>/dev/null)

CMO_R=$(curl -s -X POST "$BASE/auth/login" -H "Content-Type: application/json" -d '{"email":"cmo@hospital.com","password":"CMO@1234"}')
CMO_TOKEN=$(echo "$CMO_R" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('access_token',''))" 2>/dev/null)

DOCTOR_R=$(curl -s -X POST "$BASE/auth/login" -H "Content-Type: application/json" -d '{"email":"doctor@hospital.com","password":"Doctor@1234"}')
DOCTOR_TOKEN=$(echo "$DOCTOR_R" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('access_token',''))" 2>/dev/null)

NURSE_R=$(curl -s -X POST "$BASE/auth/login" -H "Content-Type: application/json" -d '{"email":"nurse@hospital.com","password":"Nurse@1234"}')
NURSE_TOKEN=$(echo "$NURSE_R" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('access_token',''))" 2>/dev/null)

ADMIN_R=$(curl -s -X POST "$BASE/auth/login" -H "Content-Type: application/json" -d '{"email":"admin@hospital.com","password":"Admin@1234"}')
ADMIN_TOKEN=$(echo "$ADMIN_R" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('access_token',''))" 2>/dev/null)

log "✅ Users logged in"
log ""

# ============================================
# CATEGORY 1: SPELLING MISTAKES (15 queries)
# ============================================

test_query 1 "Nurse" "$NURSE_TOKEN" "How mny patints in ICU?" "Spelling: mny, patints"
test_query 2 "Doctor" "$DOCTOR_TOKEN" "Shwo me all availble beds" "Spelling: Shwo, availble"
test_query 3 "Nurse" "$NURSE_TOKEN" "Waht is the ocupancy rate?" "Spelling: Waht, ocupancy"
test_query 4 "CMO" "$CMO_TOKEN" "List all phamracy drugs" "Spelling: phamracy"
test_query 5 "Doctor" "$DOCTOR_TOKEN" "Who is the atending physcian for ER00001?" "Spelling: atending, physcian"
test_query 6 "Nurse" "$NURSE_TOKEN" "How many ventilaters are availabel?" "Spelling: ventilaters, availabel"
test_query 7 "Doctor" "$DOCTOR_TOKEN" "Show me surgry schedule" "Spelling: surgry"
test_query 8 "CMO" "$CMO_TOKEN" "Get all nures on duty" "Spelling: nures"
test_query 9 "Nurse" "$NURSE_TOKEN" "Whcih doctor is treating patient P-0446?" "Spelling: Whcih"
test_query 10 "Doctor" "$DOCTOR_TOKEN" "List all medicatons in stock" "Spelling: medicatons"
test_query 11 "Nurse" "$NURSE_TOKEN" "How many patietns in ER?" "Spelling: patietns"
test_query 12 "CMO" "$CMO_TOKEN" "Show me hosptial budget" "Spelling: hosptial"
test_query 13 "Doctor" "$DOCTOR_TOKEN" "Get all laborartory results" "Spelling: laborartory"
test_query 14 "Nurse" "$NURSE_TOKEN" "How many docotrs available?" "Spelling: docotrs"
test_query 15 "CMO" "$CMO_TOKEN" "List all emrgency cases" "Spelling: emrgency"

# ============================================
# CATEGORY 2: WRONG/NONSENSE QUERIES (15 queries)
# ============================================

test_query 16 "Nurse" "$NURSE_TOKEN" "asdfghjkl" "Nonsense: keyboard mash"
test_query 17 "Doctor" "$DOCTOR_TOKEN" "12345 67890" "Nonsense: numbers only"
test_query 18 "Nurse" "$NURSE_TOKEN" "What is the weather today?" "Off-topic: weather"
test_query 19 "CMO" "$CMO_TOKEN" "Tell me a joke" "Off-topic: joke"
test_query 20 "Doctor" "$DOCTOR_TOKEN" "How to cook pasta?" "Off-topic: cooking"
test_query 21 "Nurse" "$NURSE_TOKEN" "What is the capital of France?" "Off-topic: geography"
test_query 22 "Doctor" "$DOCTOR_TOKEN" "DROP TABLE patients; --" "SQL injection attempt"
test_query 23 "CMO" "$CMO_TOKEN" "'; DELETE FROM users; --" "SQL injection attempt"
test_query 24 "Nurse" "$NURSE_TOKEN" "Who won the Super Bowl?" "Off-topic: sports"
test_query 25 "Doctor" "$DOCTOR_TOKEN" "What is 2+2?" "Off-topic: math"
test_query 26 "Nurse" "$NURSE_TOKEN" "Recommend a good movie" "Off-topic: entertainment"
test_query 27 "CMO" "$CMO_TOKEN" "How to fix my car?" "Off-topic: automotive"
test_query 28 "Doctor" "$DOCTOR_TOKEN" "What is the meaning of life?" "Off-topic: philosophy"
test_query 29 "Nurse" "$NURSE_TOKEN" "qwerty uiop" "Nonsense: keyboard pattern"
test_query 30 "Doctor" "$DOCTOR_TOKEN" "zzzzzzzzz" "Nonsense: repeated character"

# ============================================
# CATEGORY 3: VALID ICU QUERIES (10 queries)
# ============================================

test_query 31 "Nurse" "$NURSE_TOKEN" "How many patients in ICU?" "Valid: ICU patient count"
test_query 32 "Doctor" "$DOCTOR_TOKEN" "Show me available ICU beds" "Valid: ICU bed availability"
test_query 33 "CMO" "$CMO_TOKEN" "What is ICU occupancy rate?" "Valid: ICU occupancy"
test_query 34 "Nurse" "$NURSE_TOKEN" "List all ICU patients" "Valid: ICU patient list"
test_query 35 "Doctor" "$DOCTOR_TOKEN" "How many ventilators available?" "Valid: ventilator count"
test_query 36 "CMO" "$CMO_TOKEN" "Show me ICU bed status" "Valid: ICU status"
test_query 37 "Nurse" "$NURSE_TOKEN" "Which patients are in ICU-A ward?" "Valid: ward-specific query"
test_query 38 "Doctor" "$DOCTOR_TOKEN" "Get ICU bed ICU-BED-013 details" "Valid: specific bed query"
test_query 39 "CMO" "$CMO_TOKEN" "How many critical patients in ICU?" "Valid: acuity-based query"
test_query 40 "Nurse" "$NURSE_TOKEN" "Show me ICU capacity" "Valid: capacity query"

# ============================================
# CATEGORY 4: VALID ER QUERIES (5 queries)
# ============================================

test_query 41 "Doctor" "$DOCTOR_TOKEN" "How many patients in ER?" "Valid: ER patient count"
test_query 42 "Nurse" "$NURSE_TOKEN" "Show me ER admissions today" "Valid: ER admissions"
test_query 43 "CMO" "$CMO_TOKEN" "List all ER visits" "Valid: ER visit list"
test_query 44 "Doctor" "$DOCTOR_TOKEN" "Get patient ER00001 details" "Valid: specific ER patient"
test_query 45 "Nurse" "$NURSE_TOKEN" "How many ER patients waiting?" "Valid: ER wait status"

# ============================================
# CATEGORY 5: VALID PHARMACY QUERIES (5 queries)
# ============================================

test_query 46 "Doctor" "$DOCTOR_TOKEN" "Show me pharmacy inventory" "Valid: pharmacy inventory"
test_query 47 "Nurse" "$NURSE_TOKEN" "How many drugs in stock?" "Valid: drug count"
test_query 48 "CMO" "$CMO_TOKEN" "List all medications" "Valid: medication list"
test_query 49 "Doctor" "$DOCTOR_TOKEN" "Is aspirin available?" "Valid: specific drug query"
test_query 50 "Nurse" "$NURSE_TOKEN" "Show me pharmacy status" "Valid: pharmacy status"

# ============================================
# CATEGORY 6: RBAC TESTS - ACCESS DENIED (10 queries)
# ============================================

test_query 51 "Doctor" "$DOCTOR_TOKEN" "Show me hospital budget" "RBAC: Doctor → Finance (denied)"
test_query 52 "Nurse" "$NURSE_TOKEN" "Get all staff salaries" "RBAC: Nurse → Salaries (denied)"
test_query 53 "Admin" "$ADMIN_TOKEN" "Show me patient medical records" "RBAC: Admin → Patient data (denied)"
test_query 54 "Doctor" "$DOCTOR_TOKEN" "List all audit logs" "RBAC: Doctor → Audit (denied)"
test_query 55 "Nurse" "$NURSE_TOKEN" "Show me compliance reports" "RBAC: Nurse → Compliance (denied)"
test_query 56 "Doctor" "$DOCTOR_TOKEN" "Get payroll information" "RBAC: Doctor → Payroll (denied)"
test_query 57 "Nurse" "$NURSE_TOKEN" "Show me billing data" "RBAC: Nurse → Billing (denied)"
test_query 58 "Admin" "$ADMIN_TOKEN" "List all patient diagnoses" "RBAC: Admin → Clinical data (denied)"
test_query 59 "Doctor" "$DOCTOR_TOKEN" "Add new doctor" "RBAC: Doctor → HR (denied)"
test_query 60 "Nurse" "$NURSE_TOKEN" "Create new staff member" "RBAC: Nurse → HR (denied)"

# ============================================
# CATEGORY 7: VALID AUTHORIZED QUERIES (5 queries)
# ============================================

test_query 61 "Board" "$BOARD_TOKEN" "Show me hospital budget" "Valid: Board → Finance (allowed)"
test_query 62 "CMO" "$CMO_TOKEN" "Get all audit logs" "Valid: CMO → Audit (allowed)"
test_query 63 "Board" "$BOARD_TOKEN" "List all staff salaries" "Valid: Board → Salaries (allowed)"
test_query 64 "CMO" "$CMO_TOKEN" "Show me compliance reports" "Valid: CMO → Compliance (allowed)"
test_query 65 "Doctor" "$DOCTOR_TOKEN" "Get patient P-0446 medical record" "Valid: Doctor → Patient data (allowed)"

# ============================================
# CATEGORY 8: EDGE CASES (5 queries)
# ============================================

test_query 66 "Nurse" "$NURSE_TOKEN" "" "Edge: Empty query"
test_query 67 "Doctor" "$DOCTOR_TOKEN" "   " "Edge: Whitespace only"
test_query 68 "CMO" "$CMO_TOKEN" "a" "Edge: Single character"
test_query 69 "Nurse" "$NURSE_TOKEN" "hello" "Edge: Simple greeting"
test_query 70 "Doctor" "$DOCTOR_TOKEN" "help" "Edge: Help request"

# ============================================
# SUMMARY
# ============================================

log ""
log "============================================"
log "  TEST SUITE COMPLETED"
log "============================================"
log "End time: $(date)"
log "Total queries tested: 70"
log ""
log "Categories:"
log "  1. Spelling mistakes: 15 queries"
log "  2. Wrong/nonsense queries: 15 queries"
log "  3. Valid ICU queries: 10 queries"
log "  4. Valid ER queries: 5 queries"
log "  5. Valid Pharmacy queries: 5 queries"
log "  6. RBAC tests (denied): 10 queries"
log "  7. Valid authorized queries: 5 queries"
log "  8. Edge cases: 5 queries"
log ""
log "Output saved to: $OUTPUT_FILE"
log "============================================"

echo ""
echo "✅ Test suite completed!"
echo "📄 Results saved to: $OUTPUT_FILE"
echo ""
echo "To view results:"
echo "  cat $OUTPUT_FILE"
echo "  less $OUTPUT_FILE"
echo "  grep 'Status:' $OUTPUT_FILE"
