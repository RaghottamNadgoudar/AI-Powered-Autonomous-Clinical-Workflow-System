#!/bin/bash

# Test script to verify patient P-0446 vs P-0466 data
# This will show what's actually in the database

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

# Query 1: Patient P-0446
echo "=== Query 1: Who is attending physician for P-0446? ==="
curl -s -X POST "$BASE_URL/query" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query": "Who is the attending physician for patient P-0446?"}' | jq '.'

echo ""
echo ""

# Query 2: Patient P-0466
echo "=== Query 2: Who is attending physician for P-0466? ==="
curl -s -X POST "$BASE_URL/query" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query": "Who is the attending physician for patient P-0466?"}' | jq '.'

echo ""
echo ""

# Query 3: Show all ER patients
echo "=== Query 3: Show all ER patients ==="
curl -s -X POST "$BASE_URL/query" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query": "Show me all patients in the ER"}' | jq '.'

echo ""
echo ""

# Query 4: Show all ICU patients
echo "=== Query 4: Show all ICU patients ==="
curl -s -X POST "$BASE_URL/query" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"query": "Show me all patients in ICU"}' | jq '.'

echo ""
echo "=== Test Complete ==="
