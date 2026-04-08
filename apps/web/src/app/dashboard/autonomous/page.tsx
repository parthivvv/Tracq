"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  BrainCircuit,
  Bug,
  FlaskConical,
  Loader2,
  Play,
  Search,
  TrendingUp,
  CheckCircle2,
  XCircle,
  Clock,
  DollarSign,
  ChevronDown,
  ChevronRight,
  Wrench,
} from "lucide-react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { StatusBadge } from "@/components/status-badge";
import type { Agent, AgentRun, AgentToolCallLog } from "@/types/api";

type AgentType = "root_cause" | "test_explorer" | "improvement";

interface AgentConfig {
  type: AgentType;
  name: string;
  description: string;
  icon: React.ComponentType<{ className?: string }>;
  color: string;
  bgColor: string;
}

const AGENT_CONFIGS: AgentConfig[] = [
  {
    type: "root_cause",
    name: "Root Cause Analysis",
    description:
      "Examines failed traces, queries error patterns, consults the knowledge graph, and produces a structured root cause report with suggested fixes.",
    icon: Bug,
    color: "text-red-600",
    bgColor: "bg-red-50",
  },
  {
    type: "test_explorer",
    name: "Test Explorer",
    description:
      "Maps your agent's failure surface. Understands tools and behavior, identifies coverage gaps, generates targeted tests, and iterates.",
    icon: Search,
    color: "text-blue-600",
    bgColor: "bg-blue-50",
  },
  {
    type: "improvement",
    name: "Continuous Improvement",
    description:
      "Monitors health metrics, detects anomalies, reviews test coverage, generates tests for new failures, retires stale tests.",
    icon: TrendingUp,
    color: "text-emerald-600",
    bgColor: "bg-emerald-50",
  },
];

export default function AutonomousAgentsPage() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [selectedAgent, setSelectedAgent] = useState<string>("");
  const [activeRun, setActiveRun] = useState<AgentRun | null>(null);
  const [runHistory, setRunHistory] = useState<AgentRun[]>([]);
  const [loading, setLoading] = useState(true);

  // Root cause extras
  const [rcTraceId, setRcTraceId] = useState("");
  const [rcDescription, setRcDescription] = useState("");

  // Explorer extras
  const [exploreFocus, setExploreFocus] = useState("");

  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    api
      .listAgents()
      .then((r) => {
        setAgents(r.items);
        if (r.items.length > 0) setSelectedAgent(r.items[0].id);
      })
      .catch(() => {})
      .finally(() => setLoading(false));

    api
      .listAgentRuns()
      .then((r) => setRunHistory(r.runs))
      .catch(() => {});

    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, []);

  const pollRun = useCallback((runId: string) => {
    if (pollRef.current) clearInterval(pollRef.current);
    pollRef.current = setInterval(async () => {
      try {
        const run = await api.getAgentRun(runId);
        setActiveRun(run);
        if (run.status !== "running") {
          if (pollRef.current) clearInterval(pollRef.current);
          // Refresh history
          api.listAgentRuns().then((r) => setRunHistory(r.runs)).catch(() => {});
        }
      } catch {
        if (pollRef.current) clearInterval(pollRef.current);
      }
    }, 2000);
  }, []);

  async function triggerAgent(type: AgentType) {
    if (!selectedAgent) return;
    setActiveRun({ run_id: "", status: "running", agent_type: type });

    try {
      let run: AgentRun;
      if (type === "root_cause") {
        run = await api.triggerRootCause({
          agent_id: selectedAgent,
          trace_id: rcTraceId || undefined,
          description: rcDescription || undefined,
        });
      } else if (type === "test_explorer") {
        run = await api.triggerExploration({
          agent_id: selectedAgent,
          focus: exploreFocus || undefined,
        });
      } else {
        run = await api.triggerImprovement({ agent_id: selectedAgent });
      }
      setActiveRun(run);
      pollRun(run.run_id);
    } catch {
      setActiveRun(null);
    }
  }

  if (loading) {
    return (
      <div className="space-y-4">
        {[1, 2, 3].map((i) => (
          <div key={i} className="h-32 animate-pulse rounded-xl bg-card/50" />
        ))}
      </div>
    );
  }

  return (
    <div className="space-y-8">
      {/* Agent selector */}
      <div className="flex items-center gap-4">
        <label className="text-[13px] font-medium text-muted-foreground">
          Agent
        </label>
        <select
          value={selectedAgent}
          onChange={(e) => setSelectedAgent(e.target.value)}
          className="h-9 rounded-lg border border-input bg-background px-3 text-[13px] outline-none focus:ring-2 focus:ring-ring"
        >
          {agents.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name} ({a.id.slice(0, 8)})
            </option>
          ))}
        </select>
        {agents.length === 0 && (
          <p className="text-[13px] text-muted-foreground">
            No agents registered yet. Send traces first.
          </p>
        )}
      </div>

      {/* Agent cards */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-3">
        {AGENT_CONFIGS.map((config) => (
          <AgentCard
            key={config.type}
            config={config}
            disabled={!selectedAgent}
            isRunning={
              activeRun?.agent_type === config.type &&
              activeRun?.status === "running"
            }
            onTrigger={() => triggerAgent(config.type)}
          >
            {config.type === "root_cause" && (
              <div className="mt-3 space-y-2">
                <Input
                  placeholder="Trace ID (optional — analyze specific trace)"
                  value={rcTraceId}
                  onChange={(e) => setRcTraceId(e.target.value)}
                  className="h-8 text-[12px]"
                />
                <Textarea
                  placeholder="Additional context (optional)"
                  value={rcDescription}
                  onChange={(e) => setRcDescription(e.target.value)}
                  rows={2}
                  className="text-[12px]"
                />
              </div>
            )}
            {config.type === "test_explorer" && (
              <div className="mt-3">
                <Input
                  placeholder="Focus area (optional — e.g. 'search tool failures')"
                  value={exploreFocus}
                  onChange={(e) => setExploreFocus(e.target.value)}
                  className="h-8 text-[12px]"
                />
              </div>
            )}
          </AgentCard>
        ))}
      </div>

      {/* Active run results */}
      {activeRun && <RunResults run={activeRun} />}

      {/* Recent runs */}
      {runHistory.length > 0 && (
        <div className="space-y-3">
          <h3 className="text-[14px] font-semibold">Recent runs</h3>
          <div className="space-y-2">
            {runHistory.slice(0, 10).map((run) => (
              <RunHistoryRow
                key={run.run_id}
                run={run}
                onView={() => {
                  api.getAgentRun(run.run_id).then(setActiveRun).catch(() => {});
                }}
              />
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function AgentCard({
  config,
  disabled,
  isRunning,
  onTrigger,
  children,
}: {
  config: AgentConfig;
  disabled: boolean;
  isRunning: boolean;
  onTrigger: () => void;
  children?: React.ReactNode;
}) {
  const Icon = config.icon;
  return (
    <Card className="flex flex-col">
      <CardHeader className="pb-3">
        <div className="flex items-start gap-3">
          <div
            className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-xl ${config.bgColor}`}
          >
            <Icon className={`h-5 w-5 ${config.color}`} />
          </div>
          <div className="min-w-0 flex-1">
            <CardTitle className="text-[14px] font-semibold">
              {config.name}
            </CardTitle>
            <p className="mt-1 text-[12px] leading-relaxed text-muted-foreground">
              {config.description}
            </p>
          </div>
        </div>
      </CardHeader>
      <CardContent className="flex flex-1 flex-col pt-0">
        {children}
        <div className="mt-auto pt-4">
          <Button
            onClick={onTrigger}
            disabled={disabled || isRunning}
            className="w-full"
            size="sm"
          >
            {isRunning ? (
              <>
                <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" />
                Running...
              </>
            ) : (
              <>
                <Play className="mr-2 h-3.5 w-3.5" />
                Run
              </>
            )}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

function RunResults({ run }: { run: AgentRun }) {
  const [expandedTool, setExpandedTool] = useState<number | null>(null);

  const config = AGENT_CONFIGS.find((c) => c.type === run.agent_type);
  const Icon = config?.icon || BrainCircuit;

  if (run.status === "running") {
    return (
      <Card>
        <CardContent className="flex items-center gap-4 p-6">
          <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
          <div>
            <p className="text-[14px] font-medium">
              {config?.name || "Agent"} is working...
            </p>
            <p className="text-[12px] text-muted-foreground">
              The agent is autonomously investigating. This typically takes
              30-120 seconds.
            </p>
          </div>
        </CardContent>
      </Card>
    );
  }

  if (run.status === "error") {
    return (
      <Card className="border-red-200 bg-red-50/50">
        <CardContent className="p-6">
          <div className="flex items-center gap-2">
            <XCircle className="h-4 w-4 text-red-500" />
            <p className="text-[14px] font-medium text-red-700">
              Agent run failed
            </p>
          </div>
          <p className="mt-1 text-[12px] text-red-600">
            {run.error || "An unexpected error occurred"}
          </p>
        </CardContent>
      </Card>
    );
  }

  if (run.status !== "completed" || !run.result) return null;

  const result = run.result;
  const output = result.structured_output;
  const hasStructuredOutput = Object.keys(output).length > 0;

  return (
    <div className="space-y-4">
      {/* Summary bar */}
      <Card>
        <CardContent className="flex flex-wrap items-center gap-6 p-5">
          <div className="flex items-center gap-2">
            <div
              className={`flex h-8 w-8 items-center justify-center rounded-lg ${config?.bgColor || "bg-muted"}`}
            >
              <Icon className={`h-4 w-4 ${config?.color || ""}`} />
            </div>
            <div>
              <p className="text-[13px] font-semibold">
                {config?.name} — Complete
              </p>
              <p className="text-[11px] text-muted-foreground">
                {result.stopped_reason}
              </p>
            </div>
          </div>
          <div className="flex gap-6 text-center">
            <div>
              <p className="text-[16px] font-semibold tabular-nums">
                {result.iterations}
              </p>
              <p className="text-[10px] text-muted-foreground">Iterations</p>
            </div>
            <div>
              <p className="text-[16px] font-semibold tabular-nums">
                {result.tool_calls.length}
              </p>
              <p className="text-[10px] text-muted-foreground">Tool calls</p>
            </div>
            <div className="flex items-center gap-1">
              <DollarSign className="h-3 w-3 text-muted-foreground" />
              <p className="text-[16px] font-semibold tabular-nums">
                {result.total_cost_usd.toFixed(4)}
              </p>
              <p className="text-[10px] text-muted-foreground">cost</p>
            </div>
            <div className="flex items-center gap-1">
              <Clock className="h-3 w-3 text-muted-foreground" />
              <p className="text-[16px] font-semibold tabular-nums">
                {(result.total_duration_ms / 1000).toFixed(1)}s
              </p>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Structured output */}
      {hasStructuredOutput && (
        <StructuredOutput
          agentType={run.agent_type}
          data={output}
        />
      )}

      {/* Raw output (fallback or additional) */}
      {result.output && !hasStructuredOutput && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-[14px]">Agent output</CardTitle>
          </CardHeader>
          <CardContent className="pt-0">
            <pre className="max-h-96 overflow-auto rounded-lg bg-muted/50 p-4 font-mono text-[12px] leading-relaxed whitespace-pre-wrap">
              {result.output}
            </pre>
          </CardContent>
        </Card>
      )}

      {/* Tool call log */}
      {result.tool_calls.length > 0 && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-[14px]">
              Tool call trace ({result.tool_calls.length} calls)
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-1 pt-0">
            {result.tool_calls.map((tc, i) => (
              <ToolCallRow
                key={i}
                index={i}
                tc={tc}
                expanded={expandedTool === i}
                onToggle={() =>
                  setExpandedTool(expandedTool === i ? null : i)
                }
              />
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function StructuredOutput({
  agentType,
  data,
}: {
  agentType: string;
  data: Record<string, unknown>;
}) {
  // Render structured output based on agent type
  if (agentType === "root_cause") return <RootCauseOutput data={data} />;
  if (agentType === "test_explorer") return <ExplorerOutput data={data} />;
  if (agentType === "improvement") return <ImprovementOutput data={data} />;

  return (
    <Card>
      <CardContent className="p-5">
        <pre className="overflow-auto font-mono text-[12px]">
          {JSON.stringify(data, null, 2)}
        </pre>
      </CardContent>
    </Card>
  );
}

function RootCauseOutput({ data }: { data: Record<string, unknown> }) {
  const rc = data.root_cause as Record<string, unknown> | undefined;
  const fixes = (data.suggested_fixes || []) as Record<string, unknown>[];
  const affected = (data.affected_tools || []) as Record<string, unknown>[];
  const risk = data.risk_assessment as Record<string, unknown> | undefined;

  return (
    <div className="space-y-4">
      {rc && (
        <Card className="border-red-200/50 bg-red-50/30">
          <CardContent className="p-5">
            <div className="flex items-start gap-3">
              <Bug className="mt-0.5 h-5 w-5 shrink-0 text-red-500" />
              <div>
                <p className="text-[14px] font-semibold">
                  {String(rc.summary || "Root cause identified")}
                </p>
                <div className="mt-1 flex gap-2">
                  <StatusBadge status={String(rc.category || "unknown")} />
                  <span className="text-[12px] text-muted-foreground">
                    Confidence: {((Number(rc.confidence) || 0) * 100).toFixed(0)}%
                  </span>
                </div>
                {rc.details ? (
                  <p className="mt-3 text-[13px] leading-relaxed text-muted-foreground">
                    {String(rc.details)}
                  </p>
                ) : null}
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      {risk && (
        <div className="grid grid-cols-3 gap-3">
          <Card className="bg-card/50">
            <CardContent className="p-4 text-center">
              <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                Severity
              </p>
              <p className="mt-1 text-[14px] font-semibold">
                {String(risk.severity || "—")}
              </p>
            </CardContent>
          </Card>
          <Card className="bg-card/50">
            <CardContent className="p-4 text-center">
              <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                Blast radius
              </p>
              <p className="mt-1 text-[12px]">
                {String(risk.blast_radius || "—")}
              </p>
            </CardContent>
          </Card>
          <Card className="bg-card/50">
            <CardContent className="p-4 text-center">
              <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                Recurrence
              </p>
              <p className="mt-1 text-[14px] font-semibold">
                {String(risk.recurrence_likelihood || "—")}
              </p>
            </CardContent>
          </Card>
        </div>
      )}

      {affected.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-[13px]">Affected tools</CardTitle>
          </CardHeader>
          <CardContent className="pt-0">
            <div className="space-y-2">
              {affected.map((t, i) => (
                <div
                  key={i}
                  className="flex items-center gap-3 rounded-lg bg-muted/40 px-3 py-2"
                >
                  <Wrench className="h-3.5 w-3.5 text-muted-foreground" />
                  <span className="font-mono text-[12px] font-medium">
                    {String(t.tool || "")}
                  </span>
                  <span className="flex-1 text-[12px] text-muted-foreground">
                    {String(t.error || "")}
                  </span>
                  <span className="text-[11px] text-muted-foreground">
                    {String(t.frequency || "")}
                  </span>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {fixes.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-[13px]">Suggested fixes</CardTitle>
          </CardHeader>
          <CardContent className="pt-0">
            <div className="space-y-2">
              {fixes.map((f, i) => (
                <div
                  key={i}
                  className="rounded-lg border border-border/50 p-3"
                >
                  <div className="flex items-center gap-2">
                    <span
                      className={`inline-block rounded px-1.5 py-0.5 text-[10px] font-medium ${
                        f.priority === "high"
                          ? "bg-red-100 text-red-700"
                          : f.priority === "medium"
                            ? "bg-amber-100 text-amber-700"
                            : "bg-muted text-muted-foreground"
                      }`}
                    >
                      {String(f.priority)}
                    </span>
                    <span className="text-[11px] text-muted-foreground">
                      Effort: {String(f.effort || "—")}
                    </span>
                  </div>
                  <p className="mt-1 text-[13px]">{String(f.fix || "")}</p>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function ExplorerOutput({ data }: { data: Record<string, unknown> }) {
  const summary = data.exploration_summary as Record<string, unknown> | undefined;
  const failures = (data.failure_map || []) as Record<string, unknown>[];
  const gaps = (data.coverage_gaps || []) as Record<string, unknown>[];
  const nextSteps = (data.next_steps || []) as string[];

  return (
    <div className="space-y-4">
      {summary && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {[
            { label: "Tests run", value: summary.total_tests_run },
            { label: "Passed", value: summary.passed },
            { label: "Failed", value: summary.failed },
            { label: "New tests saved", value: summary.new_tests_saved },
          ].map((s) => (
            <Card key={s.label} className="bg-card/50">
              <CardContent className="p-4 text-center">
                <p className="text-[20px] font-semibold tabular-nums">
                  {String(s.value ?? 0)}
                </p>
                <p className="text-[11px] text-muted-foreground">{s.label}</p>
              </CardContent>
            </Card>
          ))}
        </div>
      )}

      {failures.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-[13px]">
              Failure map ({failures.length} issues)
            </CardTitle>
          </CardHeader>
          <CardContent className="pt-0">
            <div className="space-y-2">
              {failures.map((f, i) => (
                <div
                  key={i}
                  className="rounded-lg border border-border/50 p-3"
                >
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[12px] font-medium">
                      {String(f.tool || "")}
                    </span>
                    <StatusBadge status={String(f.fault_type || "")} />
                    <span
                      className={`ml-auto rounded px-1.5 py-0.5 text-[10px] font-medium ${
                        f.severity === "critical"
                          ? "bg-red-100 text-red-700"
                          : f.severity === "high"
                            ? "bg-orange-100 text-orange-700"
                            : "bg-muted text-muted-foreground"
                      }`}
                    >
                      {String(f.severity || "")}
                    </span>
                  </div>
                  <p className="mt-1 text-[12px] text-muted-foreground">
                    {String(f.agent_behavior || "")}
                  </p>
                  {f.recommendation ? (
                    <p className="mt-1 text-[12px]">
                      Fix: {String(f.recommendation)}
                    </p>
                  ) : null}
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {gaps.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-[13px]">Coverage gaps</CardTitle>
          </CardHeader>
          <CardContent className="pt-0">
            <div className="space-y-1.5">
              {gaps.map((g, i) => (
                <div
                  key={i}
                  className="flex items-center justify-between rounded-lg bg-muted/40 px-3 py-2"
                >
                  <span className="text-[12px]">{String(g.gap || "")}</span>
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                      g.risk === "high"
                        ? "bg-red-100 text-red-700"
                        : "bg-amber-100 text-amber-700"
                    }`}
                  >
                    {String(g.risk || "medium")} risk
                  </span>
                </div>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {nextSteps.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-[13px]">Next steps</CardTitle>
          </CardHeader>
          <CardContent className="pt-0">
            <ul className="space-y-1">
              {nextSteps.map((step, i) => (
                <li
                  key={i}
                  className="flex items-start gap-2 text-[12px] text-muted-foreground"
                >
                  <span className="mt-0.5 text-[10px]">
                    {i + 1}.
                  </span>
                  {step}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function ImprovementOutput({ data }: { data: Record<string, unknown> }) {
  const health = data.health_status as Record<string, unknown> | undefined;
  const anomalies = (data.anomalies || []) as Record<string, unknown>[];
  const suiteActions = data.test_suite_actions as Record<string, unknown> | undefined;
  const recommendations = (data.recommendations || []) as Record<string, unknown>[];

  return (
    <div className="space-y-4">
      {health && (
        <Card
          className={
            health.overall === "healthy"
              ? "border-emerald-200/50 bg-emerald-50/30"
              : health.overall === "degraded"
                ? "border-amber-200/50 bg-amber-50/30"
                : "border-red-200/50 bg-red-50/30"
          }
        >
          <CardContent className="p-5">
            <div className="flex items-center gap-3">
              <StatusBadge status={String(health.overall || "unknown")} />
              <span className="text-[14px] font-semibold">
                Agent health: {String(health.overall || "unknown")}
              </span>
            </div>
            <div className="mt-3 grid grid-cols-3 gap-4">
              {(
                [
                  ["Error rate", health.error_rate],
                  ["P95 latency", health.p95_latency_ms],
                  ["Cost/trace", health.cost_per_trace],
                ] as [string, unknown][]
              ).map(([label, metric]) => {
                const m = metric as Record<string, unknown> | undefined;
                if (!m) return null;
                return (
                  <div key={label}>
                    <p className="text-[11px] text-muted-foreground">
                      {label}
                    </p>
                    <p className="text-[13px] font-medium tabular-nums">
                      {String(m.current ?? "—")}
                    </p>
                    <p className="text-[11px] text-muted-foreground">
                      baseline: {String(m.baseline ?? "—")} ·{" "}
                      {String(m.trend ?? "")}
                    </p>
                  </div>
                );
              })}
            </div>
          </CardContent>
        </Card>
      )}

      {anomalies.length > 0 &&
        !("info" in anomalies[0]) && (
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-[13px]">
                Anomalies detected ({anomalies.length})
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2 pt-0">
              {anomalies.map((a, i) => (
                <div
                  key={i}
                  className={`rounded-lg border p-3 ${
                    a.severity === "critical"
                      ? "border-red-200 bg-red-50/50"
                      : "border-amber-200 bg-amber-50/50"
                  }`}
                >
                  <div className="flex items-center gap-2">
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                        a.severity === "critical"
                          ? "bg-red-100 text-red-700"
                          : "bg-amber-100 text-amber-700"
                      }`}
                    >
                      {String(a.severity)}
                    </span>
                    <span className="font-mono text-[12px]">
                      {String(a.metric || "")}
                    </span>
                  </div>
                  <p className="mt-1 text-[12px] text-muted-foreground">
                    {String(a.description || "")}
                  </p>
                </div>
              ))}
            </CardContent>
          </Card>
        )}

      {suiteActions && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-[13px]">Test suite actions</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 pt-0">
            {((suiteActions.tests_generated || []) as Record<string, unknown>[])
              .length > 0 && (
              <div>
                <p className="mb-1 text-[11px] font-medium text-emerald-600">
                  Tests generated
                </p>
                {(
                  (suiteActions.tests_generated || []) as Record<
                    string,
                    unknown
                  >[]
                ).map((t, i) => (
                  <div
                    key={i}
                    className="flex items-center gap-2 rounded bg-emerald-50 px-2 py-1.5"
                  >
                    <CheckCircle2 className="h-3 w-3 text-emerald-500" />
                    <span className="font-mono text-[12px]">
                      {String(t.name || "")}
                    </span>
                    <span className="text-[11px] text-muted-foreground">
                      — {String(t.reason || "")}
                    </span>
                  </div>
                ))}
              </div>
            )}
            {((suiteActions.flaky_tests || []) as Record<string, unknown>[])
              .length > 0 && (
              <div>
                <p className="mb-1 text-[11px] font-medium text-amber-600">
                  Flaky tests
                </p>
                {(
                  (suiteActions.flaky_tests || []) as Record<string, unknown>[]
                ).map((t, i) => (
                  <div
                    key={i}
                    className="flex items-center gap-2 rounded bg-amber-50 px-2 py-1.5"
                  >
                    <span className="font-mono text-[12px]">
                      {String(t.name || "")}
                    </span>
                    <span className="text-[11px] text-muted-foreground">
                      {String(t.recommendation || "")}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {recommendations.length > 0 && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="text-[13px]">Recommendations</CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 pt-0">
            {recommendations.map((r, i) => (
              <div
                key={i}
                className="rounded-lg border border-border/50 p-3"
              >
                <div className="flex items-center gap-2">
                  <span
                    className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                      r.priority === "critical"
                        ? "bg-red-100 text-red-700"
                        : r.priority === "high"
                          ? "bg-orange-100 text-orange-700"
                          : r.priority === "medium"
                            ? "bg-amber-100 text-amber-700"
                            : "bg-muted text-muted-foreground"
                    }`}
                  >
                    {String(r.priority)}
                  </span>
                  <span className="text-[11px] text-muted-foreground">
                    {String(r.category || "")} · {String(r.effort || "")}
                  </span>
                </div>
                <p className="mt-1 text-[13px]">{String(r.action || "")}</p>
              </div>
            ))}
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function ToolCallRow({
  index,
  tc,
  expanded,
  onToggle,
}: {
  index: number;
  tc: AgentToolCallLog;
  expanded: boolean;
  onToggle: () => void;
}) {
  return (
    <div>
      <button
        onClick={onToggle}
        className="flex w-full items-center gap-3 rounded-lg bg-muted/40 px-3 py-2 text-left transition-colors hover:bg-muted/60"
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
          {tc.tool}
        </span>
        {tc.error ? (
          <XCircle className="h-3 w-3 text-red-400" />
        ) : (
          <CheckCircle2 className="h-3 w-3 text-emerald-500" />
        )}
        <span className="text-[11px] tabular-nums text-muted-foreground">
          {tc.duration_ms}ms
        </span>
      </button>
      {expanded && (
        <div className="ml-8 mt-1 grid grid-cols-2 gap-2 pb-2">
          <div>
            <p className="mb-1 text-[10px] uppercase tracking-wider text-muted-foreground">
              Input
            </p>
            <pre className="max-h-40 overflow-auto rounded-lg bg-muted/30 p-2 font-mono text-[11px]">
              {JSON.stringify(tc.input, null, 2)}
            </pre>
          </div>
          <div>
            <p className="mb-1 text-[10px] uppercase tracking-wider text-muted-foreground">
              Output
            </p>
            <pre className="max-h-40 overflow-auto rounded-lg bg-muted/30 p-2 font-mono text-[11px]">
              {typeof tc.output === "string"
                ? tc.output
                : JSON.stringify(tc.output, null, 2)}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}

function RunHistoryRow({
  run,
  onView,
}: {
  run: AgentRun;
  onView: () => void;
}) {
  const config = AGENT_CONFIGS.find((c) => c.type === run.agent_type);
  return (
    <button
      onClick={onView}
      className="flex w-full items-center gap-3 rounded-lg border border-border/50 bg-card/50 px-4 py-3 text-left transition-colors hover:bg-accent/50"
    >
      <StatusBadge
        status={
          run.status === "completed"
            ? "ok"
            : run.status === "error"
              ? "error"
              : "active"
        }
      />
      <span className="text-[13px] font-medium">
        {config?.name || run.agent_type}
      </span>
      <span className="text-[12px] text-muted-foreground">
        {run.run_id.slice(0, 20)}
      </span>
    </button>
  );
}
