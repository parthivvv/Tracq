import type {
  Agent,
  AgentRun,
  AgentUnderstanding,
  Contract,
  ContractDiff,
  DashboardOverview,
  FaultTaxonomy,
  GenerateProactiveResponse,
  ListResponse,
  MaterializeProactiveResponse,
  Organization,
  ProactiveScenario,
  ProactiveScenarioBatch,
  RunProactiveResponse,
  SimulationRunResponse,
  TestCase,
  TestPlan,
  TestResult,
  TestRun,
  TestSuite,
  Trace,
  TraceDetail,
} from "@/types/api";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

class ApiError extends Error {
  constructor(
    public status: number,
    public body: unknown,
  ) {
    super(`API error ${status}`);
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const token =
    typeof window !== "undefined" ? localStorage.getItem("token") : null;

  const res = await fetch(`${API_BASE}/api/v1${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
    cache: "no-store",
  });

  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new ApiError(res.status, body);
  }

  if (res.status === 204) return undefined as T;
  return res.json();
}

export { ApiError };

export const api = {
  // --- Auth ---
  signup: (data: { email: string; name: string; org_name: string }) =>
    request<{ access_token: string; user_id: string; org_id: string }>(
      "/auth/signup",
      { method: "POST", body: JSON.stringify(data) },
    ),
  login: (email: string, password: string) =>
    request<{ access_token: string; user_id: string; org_id: string }>(
      "/auth/login",
      { method: "POST", body: JSON.stringify({ email, password }) },
    ),

  // --- Org ---
  getOrg: () => request<Organization>("/orgs/current"),

  // --- Agents ---
  listAgents: () => request<ListResponse<Agent>>("/agents/"),
  getAgent: (id: string) => request<Agent>(`/agents/${id}`),

  // --- Traces ---
  listTraces: (params?: {
    agent_id?: string;
    cursor?: string;
    limit?: number;
  }) => {
    const sp = new URLSearchParams();
    if (params?.agent_id) sp.set("agent_id", params.agent_id);
    if (params?.cursor) sp.set("cursor", params.cursor);
    if (params?.limit) sp.set("limit", String(params.limit));
    const qs = sp.toString();
    return request<ListResponse<Trace>>(
      `/traces/${qs ? `?${qs}` : ""}`,
    );
  },
  getTrace: (id: string) => request<TraceDetail>(`/traces/${id}`),

  // --- Contracts ---
  listContracts: () => request<ListResponse<Contract>>("/contracts/"),
  getContract: (id: string) => request<Contract>(`/contracts/${id}`),
  getLatestContract: (agentId: string) =>
    request<Contract>(`/contracts/agent/${agentId}/latest`),
  inferContract: (agentId: string) =>
    request<Contract>(`/contracts/infer/${agentId}`, { method: "POST" }),
  promoteContract: (id: string) =>
    request<Contract>(`/contracts/${id}/promote`, { method: "POST" }),
  diffContract: (id: string) =>
    request<ContractDiff>(`/contracts/${id}/diff`),
  contractVersions: (agentId: string) =>
    request<ListResponse<Contract>>(
      `/contracts/agent/${agentId}/versions`,
    ),

  // --- Tests ---
  listSuites: () => request<ListResponse<TestSuite>>("/tests/suites"),
  getSuite: (id: string) =>
    request<TestSuite & { cases: TestCase[] }>(`/tests/suites/${id}`),
  runSuite: (id: string) =>
    request<TestRun>(`/tests/suites/${id}/run`, { method: "POST" }),
  getRun: (id: string) => request<TestRun>(`/tests/runs/${id}`),
  getRunResults: (id: string) =>
    request<ListResponse<TestResult>>(`/tests/runs/${id}/results`),
  compileTest: (agentId: string, traceId: string) =>
    request<TestCase>(`/tests/compile/${agentId}/${traceId}`, {
      method: "POST",
    }),

  // --- Simulations ---
  runSimulation: (payload: {
    system_prompt: string;
    tool_definitions: Record<string, unknown>[];
    initial_user_message: string;
    expected_trajectory?: Record<string, unknown>[];
    provider?: string;
    model?: string;
    fault_specs?: Record<string, unknown>[];
  }) =>
    request<SimulationRunResponse>("/simulate/run", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // --- Fault taxonomy ---
  getFaultTaxonomy: (agentId: string) =>
    request<FaultTaxonomy>(`/fault-taxonomy/${agentId}`),

  // --- Agent understanding ---
  getAgentUnderstanding: (agentId: string) =>
    request<AgentUnderstanding>(`/test-plans/${agentId}/understanding`),

  // --- Test plans ---
  generateTestPlan: (agentId: string) =>
    request<TestPlan>(`/test-plans/${agentId}/generate`, {
      method: "POST",
    }),

  // --- Conversations ---
  listConversationScenarios: (agentId: string) =>
    request<ListResponse<Record<string, unknown>>>(
      `/conversations/scenarios?agent_id=${agentId}`,
    ),
  generateConversationScenarios: (agentId: string) =>
    request<Record<string, unknown>>(
      `/conversations/scenarios/generate`,
      { method: "POST", body: JSON.stringify({ agent_id: agentId }) },
    ),
  runConversation: (scenarioId: string) =>
    request<Record<string, unknown>>(
      `/conversations/scenarios/${scenarioId}/run`,
      { method: "POST" },
    ),
  getConversationRun: (runId: string) =>
    request<Record<string, unknown>>(`/conversations/runs/${runId}`),

  // --- Autonomous agents ---
  triggerRootCause: (payload: {
    agent_id: string;
    trace_id?: string;
    description?: string;
    hours_back?: number;
  }) =>
    request<AgentRun>("/autonomous/root-cause", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  triggerExploration: (payload: {
    agent_id: string;
    focus?: string;
    max_iterations?: number;
  }) =>
    request<AgentRun>("/autonomous/explore", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  triggerImprovement: (payload: { agent_id: string }) =>
    request<AgentRun>("/autonomous/improve", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getAgentRun: (runId: string) =>
    request<AgentRun>(`/autonomous/runs/${runId}`),

  listAgentRuns: (params?: {
    agent_type?: string;
    status_filter?: string;
  }) => {
    const sp = new URLSearchParams();
    if (params?.agent_type) sp.set("agent_type", params.agent_type);
    if (params?.status_filter) sp.set("status_filter", params.status_filter);
    const qs = sp.toString();
    return request<{ runs: AgentRun[]; total: number }>(
      `/autonomous/runs${qs ? `?${qs}` : ""}`,
    );
  },

  // --- API Keys ---
  createApiKey: (name: string) =>
    request<{ id: string; name: string; key: string; created_at: string }>(
      "/api-keys",
      { method: "POST", body: JSON.stringify({ name }) },
    ),
  listApiKeys: () =>
    request<
      ListResponse<{
        id: string;
        name: string;
        last_used_at: string | null;
        created_at: string;
      }>
    >("/api-keys"),
  revokeApiKey: (id: string) =>
    request<void>(`/api-keys/${id}`, { method: "DELETE" }),

  // --- Proactive scenarios ---
  generateProactive: (agentId: string, changeSetId?: string) =>
    request<GenerateProactiveResponse>("/proactive/generate", {
      method: "POST",
      body: JSON.stringify({
        agent_id: agentId,
        ...(changeSetId ? { change_set_id: changeSetId } : {}),
      }),
    }),
  listProactiveBatches: (agentId?: string) => {
    const sp = new URLSearchParams();
    if (agentId) sp.set("agent_id", agentId);
    const qs = sp.toString();
    return request<{ items: ProactiveScenarioBatch[] }>(
      `/proactive/batches${qs ? `?${qs}` : ""}`,
    );
  },
  listProactiveScenarios: (params?: { agent_id?: string; batch_id?: string; limit?: number }) => {
    const sp = new URLSearchParams();
    if (params?.agent_id) sp.set("agent_id", params.agent_id);
    if (params?.batch_id) sp.set("batch_id", params.batch_id);
    if (params?.limit) sp.set("limit", String(params.limit));
    const qs = sp.toString();
    return request<{ items: ProactiveScenario[] }>(
      `/proactive/scenarios${qs ? `?${qs}` : ""}`,
    );
  },
  getProactiveScenario: (id: string) =>
    request<ProactiveScenario>(`/proactive/scenarios/${id}`),
  materializeProactive: (scenarioId: string) =>
    request<MaterializeProactiveResponse>("/proactive/materialize", {
      method: "POST",
      body: JSON.stringify({ scenario_id: scenarioId }),
    }),
  runProactive: (scenarioId: string) =>
    request<RunProactiveResponse>("/proactive/run", {
      method: "POST",
      body: JSON.stringify({ scenario_id: scenarioId }),
    }),

  // --- Dashboard ---
  getDashboardOverview: () =>
    request<DashboardOverview>("/dashboard/overview"),

  // --- Health ---
  health: () =>
    request<{
      status: string;
      version: string;
      services: Record<string, { status: string; latency_ms: number; error: string }>;
    }>("/health"),
};
