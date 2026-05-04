#!/bin/bash

# Test script to investigate why patient P-0381 has 2 attending physicians
# This will show all ER visits for this patient

BASE_URL="http://localhost:8000"

# Login as doctor to get access token
echo "=== Logging in as doctor ==="
LOGIN_RESPONSE=$(curl -s -X POST "$BASE_URL/auth/login" \
  -H "Content-Type: application/json" \
  -d '{"username": "doctor1", "password": "doctor123"}')

TOKEN=$(echo $LOGIN_RESPONSE | grep -o '"access_token":"[^"]*' | cut -d'"' -f4)

if [ -z "$TOKEN" ]; then
  echo "❌ Login failed"
  exit 1
fi

echo "✅ Login successful"
echo ""

# Query 1: Get all ER visits for patient P-0381
echo "=== Query 1: Show all ER visits for patient P-0381 ==="
curl -s -X POST "$BASE_URL/query" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query": "Show me all ER visits for patient P-0381 with admission dates and visit IDs"}' | jq '.'

echo ""
echo ""

# Query 2: Get the most recent visit
echo "=== Query 2: Who is the CURRENT attending physician for P-0381? ==="
curl -s -X POST "$BASE_URL/query" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query": "Show me the most recent ER visit for patient P-0381"}' | jq '.'

echo ""
echo ""

# Query 3: Count visits per patient
echo "=== Query 3: How many ER visits does P-0381 have? ==="
curl -s -X POST "$BASE_URL/query" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query": "Count the number of ER visits for patient P-0381"}' | jq '.'

echo ""
echo "=== Test Complete ==="
