#!/usr/bin/env bash
# Seed script: populates Tracq with realistic demo data
# Usage: bash scripts/seed.sh

set -euo pipefail

API="http://localhost:8000/api/v1"
EMAIL="demo@tracq.dev"
PASSWORD="tracq_demo_2026!"

echo "=== Seeding Tracq ==="

# 1. Signup
echo "Creating account..."
AUTH=$(curl -sf -X POST "$API/auth/signup" \
  -H "Content-Type: application/json" \
  -d "{\"email\":\"$EMAIL\",\"name\":\"Demo User\",\"org_name\":\"Acme AI\",\"password\":\"$PASSWORD\"}" 2>/dev/null || \
  curl -sf -X POST "$API/auth/login" \
  -H "Content-Type: application/json" \
  -d "{\"email\":\"$EMAIL\",\"password\":\"$PASSWORD\"}")

TOKEN=$(echo "$AUTH" | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")
echo "  Authenticated."

H1="Authorization: Bearer $TOKEN"
H2="Content-Type: application/json"

# 2. Create agents
echo "Creating agents..."
AGENT1=$(curl -sf -X POST "$API/agents/" -H "$H1" -H "$H2" \
  -d '{"name":"support-agent","description":"Handles customer support tickets via chat"}')
AGENT1_ID=$(echo "$AGENT1" | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")

AGENT2=$(curl -sf -X POST "$API/agents/" -H "$H1" -H "$H2" \
  -d '{"name":"research-agent","description":"Searches knowledge base and generates reports"}')
AGENT2_ID=$(echo "$AGENT2" | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")

echo "  Created: support-agent ($AGENT1_ID)"
echo "  Created: research-agent ($AGENT2_ID)"

# 3. Ingest traces for support-agent
echo "Ingesting traces..."

for i in $(seq 1 8); do
  STATUS="ok"
  COST=$(python3 -c "import random; print(round(random.uniform(0.01, 0.05), 4))")
  TOKENS=$(python3 -c "import random; print(random.randint(500, 2000))")
  DURATION=$((2000 + RANDOM % 5000))
  TOOL_LATENCY=$((50 + RANDOM % 300))
  LLM_LATENCY=$((800 + RANDOM % 1500))
  TC_STATUS=200

  # Make trace 5 a failure
  if [ "$i" -eq 5 ]; then
    STATUS="error"
    TC_STATUS=429
  fi

  # Make trace 7 a cost spike
  if [ "$i" -eq 7 ]; then
    COST="0.4200"
    TOKENS=8500
  fi

  START="2026-03-$((20 + i))T10:00:00Z"
  END="2026-03-$((20 + i))T10:00:0$((DURATION / 1000))Z"

  curl -sf -X POST "$API/traces/" -H "$H1" -H "$H2" -d "{
    \"trace_id\": \"tr_support_$(printf '%03d' $i)\",
    \"agent_id\": \"$AGENT1_ID\",
    \"name\": \"handle-ticket-$i\",
    \"status\": \"$STATUS\",
    \"started_at\": \"$START\",
    \"ended_at\": \"$END\",
    \"input_preview\": \"User: I need help with order #100$i\",
    \"output_preview\": \"Agent: I've looked into your order and resolved the issue.\",
    \"metadata\": {\"ticket_id\": \"TK-100$i\", \"priority\": \"medium\"},
    \"tool_calls\": [
      {\"id\": \"tc_${i}_1\", \"tool_name\": \"search_orders\", \"input_data\": {\"order_id\": \"100$i\"}, \"output_data\": {\"status\": \"delivered\", \"amount\": 49.99}, \"status_code\": 200, \"latency_ms\": $TOOL_LATENCY, \"started_at\": \"$START\"},
      {\"id\": \"tc_${i}_2\", \"tool_name\": \"get_customer\", \"input_data\": {\"customer_id\": \"c_$i\"}, \"output_data\": {\"name\": \"Customer $i\", \"tier\": \"gold\"}, \"status_code\": $TC_STATUS, \"latency_ms\": $((TOOL_LATENCY + 50)), \"cost_usd\": 0.001, \"started_at\": \"$START\"},
      {\"id\": \"tc_${i}_3\", \"tool_name\": \"send_email\", \"input_data\": {\"to\": \"customer$i@test.com\"}, \"output_data\": {\"sent\": true}, \"status_code\": 200, \"latency_ms\": $((TOOL_LATENCY + 100)), \"cost_usd\": 0.002, \"started_at\": \"$START\"}
    ],
    \"llm_calls\": [
      {\"id\": \"lc_${i}_1\", \"provider\": \"openai\", \"model\": \"gpt-4o\", \"prompt_tokens\": $((TOKENS / 2)), \"completion_tokens\": $((TOKENS / 4)), \"total_tokens\": $TOKENS, \"cost_usd\": $COST, \"latency_ms\": $LLM_LATENCY, \"started_at\": \"$START\"}
    ]
  }" > /dev/null
done

echo "  Ingested 8 traces for support-agent"

# 4. Ingest traces for research-agent
for i in $(seq 1 4); do
  COST=$(python3 -c "import random; print(round(random.uniform(0.03, 0.08), 4))")
  TOKENS=$(python3 -c "import random; print(random.randint(1000, 4000))")
  START="2026-03-$((25 + i))T14:00:00Z"
  END="2026-03-$((25 + i))T14:00:08Z"

  curl -sf -X POST "$API/traces/" -H "$H1" -H "$H2" -d "{
    \"trace_id\": \"tr_research_$(printf '%03d' $i)\",
    \"agent_id\": \"$AGENT2_ID\",
    \"name\": \"research-query-$i\",
    \"status\": \"ok\",
    \"started_at\": \"$START\",
    \"ended_at\": \"$END\",
    \"input_preview\": \"Research: What are the latest trends in AI agent deployment?\",
    \"output_preview\": \"Report: Based on analysis of 47 sources...\",
    \"metadata\": {\"query_type\": \"market_research\"},
    \"tool_calls\": [
      {\"id\": \"tc_r${i}_1\", \"tool_name\": \"search_knowledge_base\", \"input_data\": {\"query\": \"AI agent deployment\"}, \"output_data\": {\"results\": 47}, \"status_code\": 200, \"latency_ms\": 230, \"started_at\": \"$START\"},
      {\"id\": \"tc_r${i}_2\", \"tool_name\": \"fetch_url\", \"input_data\": {\"url\": \"https://example.com/report\"}, \"output_data\": {\"content_length\": 15000}, \"status_code\": 200, \"latency_ms\": 450, \"cost_usd\": 0.005, \"started_at\": \"$START\"}
    ],
    \"llm_calls\": [
      {\"id\": \"lc_r${i}_1\", \"provider\": \"anthropic\", \"model\": \"claude-sonnet-4-20250514\", \"prompt_tokens\": $((TOKENS / 2)), \"completion_tokens\": $((TOKENS / 3)), \"total_tokens\": $TOKENS, \"cost_usd\": $COST, \"latency_ms\": 2200, \"started_at\": \"$START\"}
    ]
  }" > /dev/null
done

echo "  Ingested 4 traces for research-agent"

# 5. Infer contracts
echo "Inferring contracts..."
curl -sf -X POST "$API/contracts/infer/$AGENT1_ID" -H "$H1" > /dev/null
curl -sf -X POST "$API/contracts/infer/$AGENT2_ID" -H "$H1" > /dev/null
echo "  Inferred contracts for both agents."

# 6. Compile tests from traces
echo "Compiling regression tests..."
curl -sf -X POST "$API/tests/compile/$AGENT1_ID/tr_support_001" -H "$H1" > /dev/null
curl -sf -X POST "$API/tests/compile/$AGENT1_ID/tr_support_005" -H "$H1" > /dev/null
curl -sf -X POST "$API/tests/compile/$AGENT2_ID/tr_research_001" -H "$H1" > /dev/null
echo "  Compiled 3 test cases."

# 7. Run tests
echo "Running test suites..."
SUITES=$(curl -sf "$API/tests/suites" -H "$H1")
SUITE_IDS=$(echo "$SUITES" | python3 -c "import sys,json; [print(s['id']) for s in json.load(sys.stdin)['items']]")

for SID in $SUITE_IDS; do
  RUN=$(curl -sf -X POST "$API/tests/suites/$SID/run" -H "$H1")
  RUN_ID=$(echo "$RUN" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('run_id', d.get('id', 'unknown')))")
  echo "  Suite $SID: dispatched run $RUN_ID (async — poll GET /tests/runs/$RUN_ID for results)"
done

echo ""
echo "=== Seed complete ==="
echo ""
echo "Login credentials:"
echo "  Email: $EMAIL"
echo ""
echo "Open: http://localhost:3000/login"
echo "  → Enter: $EMAIL"
echo "  → Dashboard loads with all data"
echo ""
echo "What you'll see:"
echo "  • 2 agents (support-agent, research-agent)"
echo "  • 12 traces (8 support + 4 research, including 1 failure + 1 cost spike)"
echo "  • 2 inferred Agent Contracts"
echo "  • 3 compiled regression tests"
echo "  • Test run results with pass/fail assertions + replay logs"
