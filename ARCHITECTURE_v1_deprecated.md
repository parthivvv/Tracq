# Tracq — Production Architecture Plan

## The Problem Statement

Tracq's value proposition is: **"Production failures automatically become chaos-tested regression tests, and your PR cannot merge if your agent regresses."**

For this to work, three things must be trustworthy:

1. **The replay must be faithful** — the simulation must reconstruct enough of the agent's real context that the LLM makes the same decisions it would in production. If the replay is too thin, the verdict is meaningless.

2. **The verdict must be precise** — when a test fails, the failure must be real (not a false positive from a bad assertion). When a test passes, the agent must actually be correct (not just "didn't crash"). If the verdict has >5% false positive rate, no team will let it block their merge queue.

3. **The execution must be durable** — if a test run is lost because the API process restarted, or a trace was dropped because ClickHouse hadn't replicated yet, the system is unreliable. Enterprise customers need guaranteed execution.

Everything else (UI, autonomous agents, economics dashboard) is secondary to these three.

---

## Part 1: Faithful Replay

### Current State
The simulation engine reconstructs an agent from:
- `system_prompt` (one string)
- `tool_definitions` (JSON schemas)
- `initial_user_message` (one string — the first user input)
- `expected_trajectory` (list of tool calls with expected outputs)

This is a single-turn reconstruction. Real agents build context across multiple turns: assistant responses that reference prior tool outputs, tool calls that depend on earlier tool results, memory that accumulates. Replaying from just the first user message means the LLM is making decisions with less context than the real agent had.

### Target Architecture

**Multi-turn context reconstruction.** The replay engine should rebuild the full message history from the captured trace, not just the initial input.

`AgentContext` should be extended:
```python
@dataclass
class AgentContext:
    system_prompt: str
    tool_definitions: list[dict]
    # CURRENT: single message
    initial_user_message: str
    # NEW: full message history from the trace
    message_history: list[dict]  # [{"role": "user", "content": "..."}, {"role": "assistant", "content": [...]}, ...]
    expected_trajectory: list[dict]
    expected_final_output: str
    # NEW: source trace metadata for replay configuration
    source_provider: str  # "anthropic", "openai", "gemini"
    source_model: str     # "claude-sonnet-4-20250514", "gpt-4o", etc.
```

**Provider-aware replay.** The suite runner should support three modes:
1. `"captured"` — replay with the same provider/model as the source trace (most faithful)
2. `"pinned"` — replay with a pinned evaluation model (consistent across runs)
3. `"default"` — current behavior (Anthropic Sonnet)

This is configurable per test suite, not hardcoded.

**Multi-turn message reconstruction.** `TraceForge` already captures `llm_call_sequence` with provider/model/tokens. It should also reconstruct the message history:
- For each LLM call in the trace, the `messages_json` and `response_content_json` fields contain the actual conversation
- The replay engine uses these to build up the message history up to the point being tested
- Then continues from there with real LLM calls

**Input-aware tool matching.** When multiple trajectory entries match the same tool name, score by normalized input similarity:
- Exact JSON match → score 1.0
- Key overlap + value similarity → score 0.0-1.0
- Fallback to positional order if scores are tied

This handles `search("foo")` vs `search("bar")` correctly.

### Acceptance Criteria
- A multi-turn conversation trace replays with the full message history, not just the first message
- A trace captured from GPT-4o can be replayed with GPT-4o (not forced to Sonnet)
- `search("foo")` and `search("bar")` return their correct captured responses regardless of call order
- A known regression (agent calls wrong tool) fails for the RIGHT reason in the test result

---

## Part 2: Precise Verdict

### Current State
The assertion engine checks:
1. "Did the agent complete?" (completion check)
2. "Did the agent produce output > 10 chars?" (output quality — basically useless)
3. "Did the agent call similar tools?" (decision consistency — name-only matching)
4. "Did the agent handle faults?" (fault recovery — "any subsequent step happened")
5. "Is cost within p95+2σ?" (only if baselines passed — currently computed but not always used)

These are all **completion metrics**, not **correctness metrics**. An agent that hallucates a confident wrong answer passes everything except maybe decision consistency.

### Target Architecture

**Four-layer verdict, each independently trustworthy:**

**Layer 1: Deterministic contract checks (fast, zero false positives)**
- Unauthorized tool calls → FAIL
- Permission violations (write without write perm) → FAIL
- Budget exceeded → FAIL
- Step limit exceeded → FAIL
- Infinite loop detected → FAIL
- `severity: "critical"` AND `severity: "error"` both must trigger failure (current bug: only "error" checked)

**Layer 2: Trajectory validation (structural correctness)**
- Tool sequence match — mode `"ordered"` by default, not `"subset"`
- Tool call count deviation — if agent calls 3x more tools than baseline, flag it
- Tool input validation — inputs must match the declared schemas
- Status assertion — if source trace was "ok", simulation must also be "ok"
- Max steps assertion — if source trace used N steps, simulation should use ≤ N+margin

`_evaluate_full()` must handle ALL assertion types generated by traceforge, not just a subset. Current bug: `status` and `max_steps` are generated but never evaluated.

**Layer 3: Statistical baselines (population-level correctness)**
- Cost bounded: simulation cost ≤ p95 + 2σ of production costs
- Duration bounded: simulation duration ≤ p95 + 2σ of production durations
- Baselines computed ONCE per suite run (not per case — wasteful and inconsistent)
- Wilson confidence intervals on pass rates for batch assertions

**Layer 4: Semantic output validation (the hard one)**

This is where we need to be genuinely thoughtful. Options:

**Option A: LLM-as-judge** (most accurate, expensive)
- Use a separate Claude call to compare expected vs actual output
- Structured prompt: "Given the task, the expected output, and the actual output, does the actual output solve the same problem correctly? Score 0-10."
- Pros: handles nuance, paraphrasing, different-but-correct answers
- Cons: $0.005-0.02 per assertion, adds 1-3s latency, introduces its own failure mode
- When to use: for cases where correctness matters more than speed (regression tests, PR gates)

**Option B: Embedding similarity** (fast, good enough for most cases)
- Use a small embedding model (e.g., `text-embedding-3-small`) to compute cosine similarity
- Threshold: 0.75 for "semantically similar"
- Pros: fast (~50ms), cheap ($0.00002 per comparison), deterministic
- Cons: misses subtle differences, doesn't understand task context
- When to use: for batch/continuous testing where speed matters

**Option C: Structured output comparison** (best for tool agents)
- For agents that produce structured outputs (JSON, specific formats), compare the structure
- Key match, value match with type coercion, nested comparison
- Pros: zero LLM cost, extremely precise for structured outputs
- Cons: only works if output is structured
- When to use: when the agent returns JSON or has a known output format

**Recommendation:** Default to Option C when output is JSON-parseable, fall back to Option B, and offer Option A as a configurable "high-confidence" mode for PR gate assertions.

### Fault Recovery Validation

Current: "any subsequent step happened" = recovered.

Target: **Semantic recovery check.** After a fault is injected:
1. Did the agent retry the failing tool? (retry detection)
2. Did the agent try an alternative path? (fallback detection)
3. Did the agent communicate the failure to the user? (graceful degradation)
4. Did the agent still produce a useful output? (task completion despite fault)

Implementation: Track the specific recovery pattern in the simulation steps, not just "something happened after."

### Acceptance Criteria
- A contract violation (unauthorized tool) fails the test with `severity: "critical"`
- An agent that returns a completely wrong answer (but is non-empty) fails the output similarity check
- Baselines are computed once per suite run, not per case
- All assertion types from traceforge (`status`, `max_steps`, `max_cost`, `max_duration`, `tool_sequence`, `output_similarity`, `no_tool_errors`) are evaluated
- Fault recovery distinguishes between "agent retried" and "agent ignored the error"

---

## Part 3: Real Auth & Authorization

### Current State
- Email-only login (no password required)
- API key scopes defined but never checked
- Role field populated but never enforced
- Any authenticated user can do anything

### Target Architecture

**Auth:** Password required on signup and login. No optional defaults.
```python
class SignupRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=255)  # REQUIRED, min 8 chars
    name: str = Field(min_length=1, max_length=255)
    org_name: str = Field(min_length=1, max_length=255)

class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=255)  # REQUIRED
```

**RBAC:** Role enforcement on every write endpoint.
```python
def require_role(*allowed_roles: str):
    """Dependency that checks user role."""
    async def check(user: CurrentUser = Depends(get_current_user)):
        if user.role not in allowed_roles and user.role != "owner":
            raise ForbiddenError(f"Requires role: {', '.join(allowed_roles)}")
        return user
    return check

# Usage:
@router.post("/contracts/infer/{agent_id}")
async def infer_contract(
    agent_id: UUID,
    user: CurrentUser = Depends(require_role("owner", "admin", "member")),
):
```

**API Key Scopes:** Enforce the `scopes` field.
- Default scopes for new keys: `["trace:write"]` (can ingest traces, nothing else)
- Explicit scopes: `["trace:write", "test:read", "test:run", "contract:read"]`
- Admin keys: `["*"]` (full access)
- API keys CANNOT create or revoke other API keys (bearer token only)

**Key resolution:** API keys resolve to a dedicated `api_key` role with their declared scopes, not to the first org member.

### Acceptance Criteria
- Cannot sign up without a password (API returns 422)
- Cannot log in without the correct password (API returns 401)
- A `viewer` role cannot create agents, run tests, or modify contracts
- An API key with `scope: ["trace:write"]` cannot run a test suite (API returns 403)
- An API key cannot create another API key

---

## Part 4: Durable Execution

### Current State
- Suite runs: `asyncio.create_task()` from API process → lost on restart
- Auto-compile: `BackgroundTasks` → best-effort, no retry
- Autonomous agents: `asyncio.create_task()` with results in process-global dict
- SSE: in-memory queues → lost on restart, single-instance only

### Target Architecture

**Celery for all long-running work.**
```
apps/worker/app/tasks/
├── health.py          (existing)
├── suite_runner.py    (NEW — run_suite_sync moved here)
├── auto_compile.py    (NEW — maybe_auto_compile moved here)
├── autonomous.py      (NEW — agent.run() dispatched here)
├── world_model.py     (NEW — ingest_trace_to_world_model moved here)
```

**Trace ingestion flow (after fix):**
```
POST /traces/ → ClickHouse insert (sync, in-request)
             → Celery: auto_compile.delay(org_id, agent_id, trace_id, status, tool_calls)
             → Celery: world_model_ingest.delay(org_id, agent_id, trace_data)
             → Redis PUBLISH: trace_ingested event
```

**Suite run flow (after fix):**
```
POST /tests/suites/{id}/run → Create TestRun in Postgres (PENDING)
                            → Celery: run_suite.delay(org_id, suite_id, run_id)
                            → Return 202 with run_id
                            
Client polls GET /tests/runs/{id} until status != PENDING/RUNNING
```

**Autonomous agent runs (after fix):**
- Store runs in Postgres (new `agent_runs` table), not process-global dict
- Celery task for execution
- Results stored in Postgres JSONB
- Frontend polls via existing endpoint (but reads from DB, not dict)

**Auto-compile retry:**
- If ClickHouse query returns no trace (propagation lag), Celery task retries with `countdown=5` (5 seconds) up to 3 times
- After 3 retries, log and give up (trace will be compiled on next occurrence via dedup)

**SSE backed by Redis pub/sub:**
- `publish_event()` → Redis PUBLISH to channel `tracq:events:{org_id}`
- SSE endpoint → Redis SUBSCRIBE to org channel
- Works across multiple API instances

### Acceptance Criteria
- Kill the API process during a suite run → run completes (Celery picks it up)
- Auto-compile succeeds even if trace arrives in ClickHouse 3 seconds after API response
- Autonomous agent results persist across API restarts
- SSE events arrive on all connected clients across multiple API instances

---

## Part 5: End-to-End Test Coverage

### What Must Be Tested
The top product loops that must work correctly:

1. **Ingest → Detail**: Send a trace via SDK → trace appears in ClickHouse → GET /traces/{id} returns full detail
2. **Ingest failure → Auto-compile → Test case**: Send a failing trace → test case auto-compiled → chaos config has real production faults
3. **Run suite → Three-layer verdict**: Run a suite with a known-bad case → contract violation detected → test FAILS with specific violation message
4. **Infer contract → Diff → Promote**: Infer contract → get diff → promote → enforced contract used in next suite run
5. **Simulation UI → Result**: POST /simulate/run → response shape matches frontend expectations → assertions rendered correctly
6. **Auth flow**: Signup with password → login with wrong password (401) → login with correct password (200) → viewer can't create agent (403)
7. **SSRF block**: Create conversation scenario with `http://169.254.169.254` → rejected
8. **SDK concurrency**: Two concurrent @lr.trace() decorators → both traces complete with correct data

### Test Infrastructure
- `apps/api/tests/` — pytest with real Postgres + ClickHouse (no mocks, per CLAUDE.md rules)
- `packages/sdk-python/tests/` — unit tests + integration tests against running API
- `apps/web/` — Playwright E2E for the top 3 user journeys

---

## Implementation Sequence

### Phase 1: Correct the verdict (weeks 1-2)
Without a trustworthy verdict, everything else is pointless.
1. Fix the blocking bugs (TestSuite import, critical severity check)
2. Evaluate ALL traceforge assertion types in `_evaluate_full()`
3. Compute baselines once per run, not per case
4. Implement embedding-based output similarity (text-embedding-3-small)
5. Improve fault recovery detection (retry vs ignore vs fallback)
6. Add end-to-end tests for verdict correctness

### Phase 2: Faithful replay (weeks 2-3)
The verdict is only as good as the replay.
7. Extend AgentContext with message_history and source_provider/model
8. TraceForge reconstructs full message history from captured LLM calls
9. Suite runner supports captured/pinned/default model modes
10. Add end-to-end tests for replay fidelity

### Phase 3: Real security (week 3)
No customer will trust an insecure platform.
11. Password required on signup/login (no optional defaults)
12. RBAC enforcement on all write endpoints
13. API key scope enforcement
14. SSRF protection hardened (DNS resolution check, HTTPS-only for non-localhost)
15. Add security tests

### Phase 4: Durable execution (week 4)
Enterprise customers need reliability.
16. Move suite runs, auto-compile, world model, autonomous agents to Celery
17. Agent runs stored in Postgres
18. SSE backed by Redis pub/sub
19. Auto-compile retry on ClickHouse propagation lag
20. Add durability tests

### Phase 5: PR Gate (weeks 5-6)
Only ship this after Phases 1-4. Ship in WARNING mode first.
21. GitHub App webhook receiver
22. Diff analyzer (detect agent-relevant changes)
23. Check executor (run suite, post results as Check Run)
24. Warning mode: post results but don't block
25. Enforcement mode: block merge if verdict fails (opt-in)

---

## What This Achieves

After 6 weeks:
- **Verdict is trustworthy**: contract enforcement + statistical baselines + embedding similarity + fault recovery analysis. False positive rate < 5%.
- **Replay is faithful**: multi-turn context, provider-aware, input-aware tool matching. Works for tool-heavy agents with stable named tools.
- **Security is real**: bcrypt passwords, RBAC, API key scopes, SSRF protection.
- **Execution is durable**: Celery tasks, Postgres-backed state, Redis pub/sub.
- **PR Gate works**: warning mode on GitHub, escalatable to enforcement.

This is a product an enterprise customer pays $50K/year for because it catches real regressions and they trust the verdict.
