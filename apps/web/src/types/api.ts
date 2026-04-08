// Core domain types mirroring backend Pydantic schemas

export interface Agent {
  id: string;
  name: string;
  description: string;
  status: string;
  created_at: string;
}

export interface Trace {
  trace_id: string;
  agent_id: string;
  name: string;
  status: "ok" | "error" | "timeout";
  started_at: string;
  ended_at: string;
  duration_ms: number;
  total_cost_usd: number;
  total_tokens: number;
  tool_call_count: number;
  llm_call_count: number;
  input_preview: string;
  output_preview: string;
}

export interface TraceDetail extends Trace {
  spans: Span[];
  tool_calls: ToolCall[];
  llm_calls: LLMCall[];
  metadata: Record<string, unknown>;
  system_prompt?: string;
  full_input?: string;
  full_output?: string;
}

export interface Span {
  span_id: string;
  parent_span_id: string;
  name: string;
  kind: string;
  status: string;
  started_at: string;
  ended_at: string;
  duration_ms: number;
}

export interface ToolCall {
  tool_name: string;
  input_data: string;
  output_data: string;
  status_code: number;
  error: string;
  latency_ms: number;
  cost_usd: number;
  started_at: string;
}

export interface LLMCall {
  provider: string;
  model: string;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost_usd: number;
  latency_ms: number;
  started_at: string;
  stop_reason?: string;
}

export interface Contract {
  id: string;
  agent_id: string;
  version: number;
  status: "draft" | "promoted" | "enforced" | "archived";
  yaml_content: string;
  parsed: Record<string, unknown>;
  inferred_from_traces: number;
  change_summary: string;
  created_at: string;
}

export interface ContractDiff {
  old_version: number | null;
  new_version: number | null;
  diffs: DiffEntry[];
  message?: string;
}

export interface DiffEntry {
  path: string;
  change: string;
  detail: string;
  severity: "info" | "warning" | "critical";
}

export interface TestSuite {
  id: string;
  agent_id: string;
  name: string;
  description: string;
  created_at: string;
  cases?: TestCase[];
}

export interface TestCase {
  id: string;
  suite_id: string;
  name: string;
  description: string;
  source: string;
  source_trace_id: string;
  assertions_count: number;
  chaos_profile: string;
  created_at: string;
}

export interface TestRun {
  id: string;
  suite_id: string;
  trigger: string;
  status: "pending" | "running" | "passed" | "failed" | "error";
  total_cases: number;
  passed: number;
  failed: number;
  errors: number;
  duration_ms: number;
  results_summary: Record<string, number>;
  created_at: string;
}

export interface TestResult {
  id: string;
  case_id: string;
  status: "passed" | "failed" | "error" | "skipped";
  duration_ms: number;
  assertion_results: AssertionResult[];
  replay_log: ReplayStep[];
  error_message: string;
}

export interface AssertionResult {
  name: string;
  passed: boolean;
  description: string;
  expected: string;
  actual: string;
  severity?: string;
}

export interface ReplayStep {
  step: number;
  action: string;
  tool_name?: string;
  tool_input?: Record<string, unknown>;
  tool_output?: Record<string, unknown>;
  tool_status_code?: number;
  was_faulted?: boolean;
  fault_type?: string;
  expected_tool_name?: string;
  decision_matches?: boolean;
  llm_text?: string;
  latency_ms: number;
  cost_usd?: number;
}

export interface Organization {
  id: string;
  name: string;
  slug: string;
  plan: string;
  created_at: string;
}

// Autonomous agents
export interface AgentRun {
  run_id: string;
  status: "running" | "completed" | "error" | "not_found";
  agent_type: "root_cause" | "test_explorer" | "improvement";
  result?: AgentRunResult;
  error?: string;
  message?: string;
}

export interface AgentRunResult {
  output: string;
  structured_output: Record<string, unknown>;
  tool_calls: AgentToolCallLog[];
  iterations: number;
  total_cost_usd: number;
  total_duration_ms: number;
  stopped_reason: string;
}

export interface AgentToolCallLog {
  tool: string;
  input: Record<string, unknown>;
  output: unknown;
  duration_ms: number;
  error: string;
}

// Fault taxonomy
export interface FaultTaxonomy {
  [toolName: string]: FaultEntry[];
}

export interface FaultEntry {
  fault_type: string;
  parameters: Record<string, unknown>;
  frequency: number;
  status_code: number;
  error_message: string;
  p95_latency_ms: number;
  source: string;
}

// Simulation
export interface SimulationResult {
  completed: boolean;
  final_output: string;
  total_cost_usd: number;
  total_duration_ms: number;
  total_prompt_tokens: number;
  total_completion_tokens: number;
  faults_injected: number;
  faults_handled: number;
  faults_caused_failure: number;
  decision_match_rate: number;
  steps: ReplayStep[];
  error: string;
}

export interface SimulationRunResponse {
  result: SimulationResult;
  assertions: AssertionResult[];
  all_passed: boolean;
}

// Agent understanding
export interface AgentUnderstanding {
  agent_id: string;
  agent_name: string;
  trace_count: number;
  system_prompt: string;
  tool_count: number;
  tools: ToolProfile[];
  typical_sequences: string[][];
  avg_cost_per_trace: number;
  p95_cost_per_trace: number;
  avg_duration_ms: number;
  success_rate: number;
  failure_modes: FailureMode[];
  constraints: Record<string, unknown>[];
  custom_event_types: string[];
}

export interface ToolProfile {
  name: string;
  call_count: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  error_rate: number;
  common_errors: { status_code: number; error: string; count: number }[];
  schema: Record<string, unknown>;
}

export interface FailureMode {
  tool: string;
  status_code: number;
  error: string;
  count: number;
}

// Test plan
export interface TestPlan {
  agent_id: string;
  agent_name: string;
  total_scenarios: number;
  scenarios: TestScenario[];
  coverage_summary: Record<string, number>;
}

export interface TestScenario {
  name: string;
  category: string;
  description: string;
  persona_name: string;
  persona_description: string;
  first_user_message: string;
  success_criteria: Record<string, unknown>[];
  fault_schedule: Record<string, unknown>[];
  priority: "high" | "medium" | "low";
  source: string;
}

// Proactive scenarios
export interface ProactiveScenarioBatch {
  id: string;
  agent_id: string;
  change_set_id: string | null;
  generation_mode: string;
  total_scenarios: number;
  summary: string;
  created_at: string;
}

export interface ProactiveScenario {
  id: string;
  batch_id: string;
  agent_id: string;
  change_set_id: string | null;
  title: string;
  description: string;
  priority: string;
  risk_score: number;
  status: "generated" | "accepted" | "dismissed" | "materialized" | "run";
  source_types: string[];
  rationale: string;
  evidence_refs: Record<string, unknown>;
  baseline_trace_ids: string[];
  materialized_case_id: string | null;
  last_run_id: string | null;
  draft_case_summary: {
    has_captured_state: boolean;
    has_assertions: boolean;
    has_chaos_config: boolean;
  };
  created_at: string;
}

export interface GenerateProactiveResponse {
  batch_id: string;
  total_scenarios: number;
  scenarios: ProactiveScenario[];
  evidence_warnings?: string[];
}

export interface MaterializeProactiveResponse {
  scenario_id: string;
  case_id: string;
  suite_id: string;
  status: string;
}

export interface RunProactiveResponse {
  scenario_id: string;
  run_id: string;
  suite_id: string;
  status: string;
  message?: string;
}

// API response wrappers
// Dashboard
export interface DashboardOverview {
  summary: {
    active_agents: number;
    traces_24h: number;
    running_runs: number;
    failed_runs_24h: number;
    open_issues: number;
    recent_warns_24h: number;
  };
  attention_items: DashboardItem[];
  activity_feed: DashboardItem[];
  health: Record<string, string>;
  generated_at: number;
}

export interface DashboardItem {
  type: string;
  entity_kind: string;
  entity_id: string;
  status?: string;
  severity?: string;
  title: string;
  summary: string;
  link?: string;
  occurred_at: string;
}

export interface LiveEvent {
  id: string;
  type: string;
  occurred_at: number;
  org_id: string;
  entity_kind: string;
  entity_id: string;
  status: string;
  severity: string;
  title: string;
  summary: string;
  agent_id?: string;
  trace_id?: string;
  run_id?: string;
  scenario_id?: string;
}

// API response wrappers
export interface ListResponse<T> {
  items: T[];
  cursor?: string | null;
  has_more?: boolean;
}
