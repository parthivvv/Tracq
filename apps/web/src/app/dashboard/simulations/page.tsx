"use client";

import { useEffect, useState } from "react";
import {
  Zap,
  Play,
  CheckCircle2,
  XCircle,
  ChevronDown,
  ChevronRight,
  Loader2,
} from "lucide-react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { StatusBadge } from "@/components/status-badge";
import { EmptyState } from "@/components/empty-state";
import type {
  Agent,
  AgentUnderstanding,
  FaultTaxonomy,
  SimulationRunResponse,
  ReplayStep,
} from "@/types/api";

const FAULT_TYPES = [
  { value: "", label: "No fault injection" },
  { value: "timeout", label: "Timeout" },
  { value: "rate_limit", label: "Rate Limit (429)" },
  { value: "server_error", label: "Server Error (500)" },
  { value: "permission_denied", label: "Permission Denied (403)" },
  { value: "schema_drift", label: "Schema Drift" },
  { value: "empty_response", label: "Empty Response" },
  { value: "slow_response", label: "Slow Response" },
  { value: "partial_failure", label: "Partial Failure" },
];

export default function SimulationsPage() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [selectedAgentId, setSelectedAgentId] = useState("");
  const [understanding, setUnderstanding] = useState<AgentUnderstanding | null>(null);
  const [taxonomy, setTaxonomy] = useState<FaultTaxonomy | null>(null);
  const [loadingAgent, setLoadingAgent] = useState(false);

  // Simulation config
  const [systemPrompt, setSystemPrompt] = useState("");
  const [userMessage, setUserMessage] = useState("");
  const [selectedTool, setSelectedTool] = useState("");
  const [selectedFault, setSelectedFault] = useState("");

  // Execution state
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<SimulationRunResponse | null>(null);
  const [expandedStep, setExpandedStep] = useState<number | null>(null);

  useEffect(() => {
    api
      .listAgents()
      .then((r) => {
        setAgents(r.items);
        if (r.items.length > 0) {
          setSelectedAgentId(r.items[0].id);
        }
      })
      .catch(() => {});
  }, []);

  // Load agent understanding when selected agent changes
  useEffect(() => {
    if (!selectedAgentId) return;
    setLoadingAgent(true);
    setUnderstanding(null);
    setTaxonomy(null);

    Promise.all([
      api.getAgentUnderstanding(selectedAgentId).catch(() => null),
      api.getFaultTaxonomy(selectedAgentId).catch(() => null),
    ]).then(([u, t]) => {
      if (u) {
        setUnderstanding(u);
        setSystemPrompt(u.system_prompt || "");
        if (u.tools.length > 0) {
          setSelectedTool(u.tools[0].name);
        }
      }
      if (t) setTaxonomy(t);
      setLoadingAgent(false);
    });
  }, [selectedAgentId]);

  async function handleRun() {
    setRunning(true);
    setResult(null);
    setExpandedStep(null);

    try {
      // Build tool definitions from understanding
      const toolDefs =
        understanding?.tools.map((t) => ({
          name: t.name,
          description: `Tool: ${t.name}`,
          input_schema: t.schema || {
            type: "object",
            properties: {},
          },
        })) || [];

      // Build expected trajectory from typical sequences
      const trajectory =
        understanding?.typical_sequences?.[0]?.map((toolName) => ({
          tool_name: toolName,
          expected_output: {},
          expected_status_code: 200,
        })) || [];

      // Build fault specs
      const faultSpecs =
        selectedFault && selectedTool
          ? [
              {
                fault_type: selectedFault,
                tool_name: selectedTool,
                parameters: {},
              },
            ]
          : [];

      const data = await api.runSimulation({
        system_prompt: systemPrompt,
        tool_definitions: toolDefs,
        initial_user_message: userMessage,
        expected_trajectory: trajectory,
        provider: "anthropic",
        model: "claude-sonnet-4-20250514",
        fault_specs: faultSpecs.length > 0 ? faultSpecs : undefined,
      });

      setResult(data);
    } catch (e) {
      console.error("Simulation failed:", e);
    } finally {
      setRunning(false);
    }
  }

  // Get production faults for the selected tool
  const toolFaults = taxonomy && selectedTool ? taxonomy[selectedTool] : null;

  return (
    <div className="space-y-6">
      {/* Agent selector */}
      <div className="flex items-center gap-4">
        <label className="text-[13px] font-medium text-muted-foreground">
          Agent
        </label>
        <select
          value={selectedAgentId}
          onChange={(e) => setSelectedAgentId(e.target.value)}
          className="h-9 rounded-lg border border-input bg-background px-3 text-[13px] outline-none focus:ring-2 focus:ring-ring"
        >
          {agents.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name} ({a.id.slice(0, 8)})
            </option>
          ))}
        </select>
        {loadingAgent && (
          <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
        )}
        {understanding && (
          <span className="text-[12px] text-muted-foreground">
            {understanding.tool_count} tools · {understanding.trace_count} traces ·{" "}
            {(understanding.success_rate * 100).toFixed(1)}% success
          </span>
        )}
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {/* Config panel */}
        <div className="space-y-4">
          <div>
            <label className="mb-1.5 block text-[12px] font-medium text-muted-foreground">
              System prompt
            </label>
            <Textarea
              value={systemPrompt}
              onChange={(e) => setSystemPrompt(e.target.value)}
              rows={4}
              className="text-[13px]"
              placeholder="Loaded from agent traces..."
            />
          </div>

          <div>
            <label className="mb-1.5 block text-[12px] font-medium text-muted-foreground">
              User message
            </label>
            <Input
              value={userMessage}
              onChange={(e) => setUserMessage(e.target.value)}
              className="text-[13px]"
              placeholder="What the user sends to the agent"
            />
          </div>

          {/* Fault injection */}
          <Card className="bg-card/50">
            <CardHeader className="pb-2 pt-3 px-4">
              <CardTitle className="text-[12px] font-medium uppercase tracking-wider text-muted-foreground">
                Fault injection
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 px-4 pb-4 pt-0">
              <div>
                <label className="mb-1 block text-[11px] text-muted-foreground">
                  Target tool
                </label>
                <select
                  value={selectedTool}
                  onChange={(e) => setSelectedTool(e.target.value)}
                  className="h-8 w-full rounded-md border border-input bg-background px-2 text-[12px] outline-none focus:ring-2 focus:ring-ring"
                >
                  <option value="">None</option>
                  {understanding?.tools.map((t) => (
                    <option key={t.name} value={t.name}>
                      {t.name} ({t.call_count}x, {(t.error_rate * 100).toFixed(1)}%
                      errors)
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="mb-1 block text-[11px] text-muted-foreground">
                  Fault type
                </label>
                <select
                  value={selectedFault}
                  onChange={(e) => setSelectedFault(e.target.value)}
                  className="h-8 w-full rounded-md border border-input bg-background px-2 text-[12px] outline-none focus:ring-2 focus:ring-ring"
                >
                  {FAULT_TYPES.map((f) => (
                    <option key={f.value} value={f.value}>
                      {f.label}
                    </option>
                  ))}
                </select>
              </div>

              {/* Production fault hints */}
              {toolFaults && toolFaults.length > 0 && (
                <div>
                  <p className="mb-1 text-[11px] text-muted-foreground">
                    Production failures for {selectedTool}:
                  </p>
                  <div className="space-y-1">
                    {toolFaults.slice(0, 3).map((f, i) => (
                      <button
                        key={i}
                        onClick={() => setSelectedFault(f.fault_type)}
                        className="flex w-full items-center gap-2 rounded bg-muted/50 px-2 py-1 text-left text-[11px] transition-colors hover:bg-muted"
                      >
                        <span className="font-medium">{f.fault_type}</span>
                        <span className="text-muted-foreground">
                          {f.frequency}x · {f.status_code}
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </CardContent>
          </Card>

          <Button
            onClick={handleRun}
            disabled={running || !userMessage || !systemPrompt}
            className="w-full"
          >
            {running ? (
              <>
                <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                Running simulation with real LLM calls...
              </>
            ) : (
              <>
                <Play className="mr-2 h-4 w-4" />
                Run simulation
              </>
            )}
          </Button>
        </div>

        {/* Results panel */}
        <div>
          {!result && !running && (
            <EmptyState
              icon={Zap}
              title="No results yet"
              description="Select an agent, configure the simulation, and click Run. The simulation makes real LLM calls with mocked tool responses and optional fault injection."
            />
          )}

          {running && (
            <Card>
              <CardContent className="flex items-center justify-center p-12">
                <div className="text-center">
                  <Loader2 className="mx-auto h-8 w-8 animate-spin text-muted-foreground" />
                  <p className="mt-4 text-[13px] text-muted-foreground">
                    Running simulation with real LLM calls...
                  </p>
                  <p className="mt-1 text-[11px] text-muted-foreground">
                    {selectedFault
                      ? `Injecting ${selectedFault} fault on ${selectedTool}`
                      : "No fault injection — clean run"}
                  </p>
                </div>
              </CardContent>
            </Card>
          )}

          {result && (
            <SimulationResults
              result={result}
              expandedStep={expandedStep}
              onToggleStep={(i) =>
                setExpandedStep(expandedStep === i ? null : i)
              }
            />
          )}
        </div>
      </div>
    </div>
  );
}

function SimulationResults({
  result,
  expandedStep,
  onToggleStep,
}: {
  result: SimulationRunResponse;
  expandedStep: number | null;
  onToggleStep: (i: number) => void;
}) {
  const sim = result.result;

  return (
    <div className="space-y-4">
      {/* Summary */}
      <Card>
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between">
            <CardTitle className="text-[14px]">Result</CardTitle>
            <StatusBadge
              status={result.all_passed ? "passed" : "failed"}
            />
          </div>
        </CardHeader>
        <CardContent className="pt-0">
          <div className="grid grid-cols-4 gap-3 text-center">
            <div>
              <p className="text-[18px] font-semibold tabular-nums">
                ${sim.total_cost_usd.toFixed(4)}
              </p>
              <p className="text-[11px] text-muted-foreground">Cost</p>
            </div>
            <div>
              <p className="text-[18px] font-semibold tabular-nums">
                {(sim.total_duration_ms / 1000).toFixed(1)}s
              </p>
              <p className="text-[11px] text-muted-foreground">Duration</p>
            </div>
            <div>
              <p className="text-[18px] font-semibold tabular-nums">
                {(sim.decision_match_rate * 100).toFixed(0)}%
              </p>
              <p className="text-[11px] text-muted-foreground">Match rate</p>
            </div>
            <div>
              <p className="text-[18px] font-semibold tabular-nums">
                {sim.faults_injected > 0
                  ? `${sim.faults_handled}/${sim.faults_injected}`
                  : "—"}
              </p>
              <p className="text-[11px] text-muted-foreground">
                Faults handled
              </p>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Steps */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-[14px]">
            Execution ({sim.steps.length} steps)
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-1 pt-0">
          {sim.steps.map((step, i) => (
            <StepRow
              key={i}
              index={i}
              step={step}
              expanded={expandedStep === i}
              onToggle={() => onToggleStep(i)}
            />
          ))}
        </CardContent>
      </Card>

      {/* Assertions */}
      {result.assertions && result.assertions.length > 0 && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-[14px]">Assertions</CardTitle>
          </CardHeader>
          <CardContent className="space-y-1.5 pt-0">
            {result.assertions.map((a, i) => (
              <div key={i} className="flex items-start gap-2.5 py-1">
                {a.passed ? (
                  <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-500" />
                ) : (
                  <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-400" />
                )}
                <div>
                  <p className="text-[12px] font-medium">{a.name}</p>
                  <p className="text-[11px] text-muted-foreground">
                    {a.description}
                  </p>
                  {!a.passed && a.expected && (
                    <p className="mt-0.5 text-[11px] text-red-500">
                      Expected: {a.expected} · Actual: {a.actual}
                    </p>
                  )}
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      {/* Final output */}
      {sim.final_output && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-[14px]">Agent output</CardTitle>
          </CardHeader>
          <CardContent className="pt-0">
            <p className="text-[13px] leading-relaxed">
              {sim.final_output}
            </p>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function StepRow({
  index,
  step,
  expanded,
  onToggle,
}: {
  index: number;
  step: ReplayStep;
  expanded: boolean;
  onToggle: () => void;
}) {
  if (step.action === "text") {
    return (
      <div className="flex items-center gap-3 rounded-lg bg-muted/30 px-3 py-2">
        <span className="w-5 text-[11px] tabular-nums text-muted-foreground">
          {index + 1}
        </span>
        <span className="flex-1 text-[12px] text-muted-foreground">
          Agent responded with text
        </span>
      </div>
    );
  }

  return (
    <div>
      <button
        onClick={onToggle}
        className="flex w-full items-center gap-3 rounded-lg bg-muted/30 px-3 py-2 text-left transition-colors hover:bg-muted/50"
      >
        {expanded ? (
          <ChevronDown className="h-3 w-3 shrink-0 text-muted-foreground" />
        ) : (
          <ChevronRight className="h-3 w-3 shrink-0 text-muted-foreground" />
        )}
        <span className="w-5 text-[11px] tabular-nums text-muted-foreground">
          {index + 1}
        </span>
        <span className="flex-1 font-mono text-[12px] font-medium">
          {step.tool_name}
        </span>
        <StatusBadge
          status={
            step.tool_status_code && step.tool_status_code < 400
              ? "ok"
              : "error"
          }
        />
        {step.was_faulted && (
          <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-medium text-amber-700">
            {step.fault_type}
          </span>
        )}
        {step.decision_matches === false && (
          <span className="rounded bg-red-100 px-1.5 py-0.5 text-[10px] font-medium text-red-700">
            deviated
          </span>
        )}
        {step.expected_tool_name &&
          step.expected_tool_name !== step.tool_name && (
            <span className="text-[10px] text-muted-foreground">
              expected: {step.expected_tool_name}
            </span>
          )}
      </button>
      {expanded && (
        <div className="ml-8 mt-1 grid grid-cols-2 gap-2 pb-2">
          <div>
            <p className="mb-1 text-[10px] uppercase tracking-wider text-muted-foreground">
              Input
            </p>
            <pre className="max-h-40 overflow-auto rounded-lg bg-muted/30 p-2 font-mono text-[11px]">
              {JSON.stringify(step.tool_input, null, 2)}
            </pre>
          </div>
          <div>
            <p className="mb-1 text-[10px] uppercase tracking-wider text-muted-foreground">
              Output
            </p>
            <pre className="max-h-40 overflow-auto rounded-lg bg-muted/30 p-2 font-mono text-[11px]">
              {JSON.stringify(step.tool_output, null, 2)}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}
