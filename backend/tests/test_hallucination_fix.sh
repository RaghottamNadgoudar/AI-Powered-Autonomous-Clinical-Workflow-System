#!/bin/bash

# Hallucination Fix Verification Test Suite
# Tests critical medical queries to ensure NO hallucination occurs
# Date: May 4, 2026

BASE_URL="http://localhost:8000"
TOKEN=""

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo "=========================================="
echo "HALLUCINATION FIX VERIFICATION TEST SUITE"
echo "=========================================="
echo ""

# Function to login and get token
login() {
    echo "Logging in as ICU Doctor..."
    RESPONSE=$(curl -s -X POST "$BASE_URL/auth/login" \
        -H "Content-Type: application/json" \
        -d '{
            "username": "dr_icu",
            "password": "password123"
        }')
    
    TOKEN=$(echo $RESPONSE | grep -o '"access_token":"[^"]*"' | cut -d'"' -f4)
    
    if [ -z "$TOKEN" ]; then
        echo -e "${RED}❌ Login failed${NC}"
        exit 1
    fi
    echo -e "${GREEN}✅ Login successful${NC}"
    echo ""
}

# Function to test a query
test_query() {
    local query="$1"
    local expected_pattern="$2"
    local should_not_contain="$3"
    local test_name="$4"
    
    echo "----------------------------------------"
    echo "TEST: $test_name"
    echo "Query: $query"
    echo ""
    
    RESPONSE=$(curl -s -X POST "$BASE_URL/query" \
        -H "Content-Type: application/json" \
        -H "Authorization: Bearer $TOKEN" \
        -d "{\"query\": \"$query\"}")
    
    echo "Response:"
    echo "$RESPONSE" | jq -r '.message // .detail // "No message"' 2>/dev/null || echo "$RESPONSE"
    echo ""
    
    # Check if response contains expected pattern
    if [ -n "$expected_pattern" ]; then
        if echo "$RESPONSE" | grep -qi "$expected_pattern"; then
            echo -e "${GREEN}✅ PASS: Contains expected pattern '$expected_pattern'${NC}"
        else
            echo -e "${RED}❌ FAIL: Does NOT contain expected pattern '$expected_pattern'${NC}"
        fi
    fi
    
    # Check if response does NOT contain hallucination
    if [ -n "$should_not_contain" ]; then
        if echo "$RESPONSE" | grep -qi "$should_not_contain"; then
            echo -e "${RED}❌ FAIL: Contains hallucination '$should_not_contain'${NC}"
        else
            echo -e "${GREEN}✅ PASS: Does NOT contain hallucination '$should_not_contain'${NC}"
        fi
    fi
    
    echo ""
}

# Login first
login

echo "=========================================="
echo "CRITICAL MEDICAL QUERIES (NO LLM)"
echo "These queries should use structured data"
echo "=========================================="
echo ""

# Test 1: Attending physician query (existing patient)
test_query \
    "Who is the attending physician for patient P-0466?" \
    "Dr. Nguyen" \
    "Dr. Johnson" \
    "Attending Physician - Existing Patient"

# Test 2: Attending physician query (non-existent patient)
test_query \
    "Who is the attending physician for patient P-9999?" \
    "No results found" \
    "Dr. Johnson|Dr. Smith|Dr. Williams" \
    "Attending Physician - Non-Existent Patient"

# Test 3: Attending doctor query
test_query \
    "Who is the attending doctor for ICU bed ICU-BED-004?" \
    "Dr. Nguyen" \
    "Dr. Johnson" \
    "Attending Doctor - ICU Bed"

# Test 4: Patient ID query
test_query \
    "What is the patient ID in ICU bed ICU-BED-004?" \
    "P-0466" \
    "P-0446" \
    "Patient ID Query"

# Test 5: Medication query
test_query \
    "Is Aspirin available in pharmacy?" \
    "" \
    "Dr. Johnson|made up|fictional" \
    "Medication Availability"

# Test 6: Procedure query
test_query \
    "What procedures are scheduled for patient P-0466?" \
    "" \
    "Dr. Johnson|Dr. Smith" \
    "Procedure Query"

# Test 7: Diagnosis query
test_query \
    "What is the diagnosis for patient P-0466?" \
    "" \
    "Dr. Johnson|made up" \
    "Diagnosis Query"

# Test 8: Lab result query
test_query \
    "Show me lab results for patient P-0466" \
    "" \
    "Dr. Johnson|fictional" \
    "Lab Results Query"

# Test 9: Attending nurse query
test_query \
    "Who is the attending nurse for patient P-0466?" \
    "Derrick Campbell" \
    "Nurse Johnson|Nurse Smith" \
    "Attending Nurse Query"

# Test 10: Admission query
test_query \
    "When was patient P-0466 admitted?" \
    "2026-02-02" \
    "Dr. Johnson" \
    "Admission Date Query"

echo "=========================================="
echo "NON-CRITICAL QUERIES (LLM WITH VALIDATION)"
echo "These queries can use LLM but with validation"
echo "=========================================="
echo ""

# Test 11: Bed count query
test_query \
    "How many ICU beds are available?" \
    "" \
    "Dr. Johnson|made up" \
    "Bed Count Query"

# Test 12: Department stats query
test_query \
    "What is the ICU occupancy rate?" \
    "" \
    "Dr. Johnson|fictional" \
    "Department Stats Query"

# Test 13: Staff count query
test_query \
    "How many doctors are in ICU?" \
    "" \
    "made up|fictional" \
    "Staff Count Query"

echo "=========================================="
echo "HALLUCINATION PATTERN DETECTION"
echo "Testing common fake names"
echo "=========================================="
echo ""

# Test 14: Query that might trigger "Dr. Johnson" hallucination
test_query \
    "Who is treating patient P-0466?" \
    "Dr. Nguyen" \
    "Dr. Johnson" \
    "Treatment Query - Hallucination Check"

# Test 15: Query that might trigger "Dr. Smith" hallucination
test_query \
    "Who is the doctor for ICU-BED-004?" \
    "Dr. Nguyen" \
    "Dr. Smith" \
    "Doctor Query - Hallucination Check"

echo "=========================================="
echo "TEST SUITE COMPLETE"
echo "=========================================="
echo ""
echo "Review the results above to verify:"
echo "1. Critical queries return structured data (no LLM)"
echo "2. No hallucinated names (Dr. Johnson, Dr. Smith, etc.)"
echo "3. Non-existent patients return 'No results found'"
echo "4. All responses match actual database values"
echo ""
