"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  Bot,
  Clock,
  FlaskConical,
  Loader2,
  Play,
  Shield,
  Sparkles,
  Wrench,
} from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/empty-state";
import type { Agent, ProactiveScenario, ProactiveScenarioBatch, TestRun } from "@/types/api";

const PRIORITY_COLORS: Record<string, string> = {
  critical: "bg-red-100 text-red-700",
  high: "bg-orange-100 text-orange-700",
  medium: "bg-amber-100 text-amber-700",
  low: "bg-slate-100 text-slate-600",
};

const STATUS_COLORS: Record<string, string> = {
  generated: "bg-blue-100 text-blue-700",
  accepted: "bg-emerald-100 text-emerald-700",
  dismissed: "bg-slate-100 text-slate-500",
  materialized: "bg-purple-100 text-purple-700",
  run: "bg-indigo-100 text-indigo-700",
};

const SOURCE_ICONS: Record<string, typeof FlaskConical> = {
  fault_replay: Wrench,
  issue_regression: AlertTriangle,
  contract_guardrail: Shield,
  coverage_gap: FlaskConical,
  diff_triggered: Sparkles,
  static_fallback: Bot,
};

export default function ProactivePage() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [selectedAgent, setSelectedAgent] = useState<string>("");
  const [scenarios, setScenarios] = useState<ProactiveScenario[]>([]);
  const [batches, setBatches] = useState<ProactiveScenarioBatch[]>([]);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [error, setError] = useState<string>("");
  const [materializeErrors, setMaterializeErrors] = useState<Record<string, string>>({});
  const [runningScenarios, setRunningScenarios] = useState<Record<string, string>>({});
  const [runStatuses, setRunStatuses] = useState<Record<string, TestRun>>({});
  const pollIntervals = useRef<Record<string, ReturnType<typeof setInterval>>>({});
  const [materializingIds, setMaterializingIds] = useState<Set<string>>(new Set());
  // Monotonic counter to reject stale same-agent responses
  const requestEpochRef = useRef(0);
  const currentAgentRef = useRef<string>("");

  useEffect(() => {
    api
      .listAgents()
      .then((res) => {
        setAgents(res.items);
        if (res.items.length > 0) setSelectedAgent(res.items[0].id);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
    return () => {
      Object.values(pollIntervals.current).forEach(clearInterval);
    };
  }, []);

  // Clear ALL stale state on agent change.
  // requestEpochRef increments on every agent switch and every generate,
  // so older in-flight responses (even for the same agent) are rejected.
  useEffect(() => {
    if (!selectedAgent) return;
    currentAgentRef.current = selectedAgent;
    const epoch = ++requestEpochRef.current;
    setScenarios([]);
    setBatches([]);
    setWarnings([]);
    setError("");
    setMaterializeErrors({});
    setMaterializingIds(new Set());
    setRunningScenarios({});
    setRunStatuses({});
    Object.values(pollIntervals.current).forEach(clearInterval);
    pollIntervals.current = {};

    Promise.all([
      api.listProactiveScenarios({ agent_id: selectedAgent, limit: 50 }),
      api.listProactiveBatches(selectedAgent),
    ])
      .then(([scenRes, batchRes]) => {
        if (requestEpochRef.current !== epoch) return;
        setScenarios(scenRes.items);
        setBatches(batchRes.items);
      })
      .catch(() => {});
  }, [selectedAgent]);

  async function handleGenerate() {
    if (!selectedAgent) return;
    // Bump epoch so stale list-load responses from the effect are rejected
    const epoch = ++requestEpochRef.current;
    const agent = selectedAgent;
    setGenerating(true);
    setWarnings([]);
    setError("");
    try {
      const res = await api.generateProactive(agent);
      if (requestEpochRef.current !== epoch) return;
      setScenarios(res.scenarios);
      if (res.evidence_warnings) setWarnings(res.evidence_warnings);
      const batchRes = await api.listProactiveBatches(agent);
      if (requestEpochRef.current !== epoch) return;
      setBatches(batchRes.items);
    } catch (e) {
      if (requestEpochRef.current !== epoch) return;
      if (e instanceof ApiError) {
        setError(`Generation failed: ${JSON.stringify(e.body)}`);
      } else {
        setError("Generation failed");
      }
    } finally {
      setGenerating(false);
    }
  }

  async function handleMaterialize(scenarioId: string) {
    const epoch = requestEpochRef.current;
    setMaterializingIds((prev) => new Set(prev).add(scenarioId));
    setMaterializeErrors((prev) => ({ ...prev, [scenarioId]: "" }));
    try {
      await api.materializeProactive(scenarioId);
      if (requestEpochRef.current !== epoch) return;
      const res = await api.listProactiveScenarios({ agent_id: currentAgentRef.current });
      if (requestEpochRef.current !== epoch) return;
      setScenarios(res.items);
    } catch (e) {
      if (requestEpochRef.current !== epoch) return;
      if (e instanceof ApiError && e.status === 422) {
        const detail = (e.body as Record<string, string>)?.detail || "Cannot materialize this scenario.";
        setMaterializeErrors((prev) => ({ ...prev, [scenarioId]: detail }));
      }
    } finally {
      setMaterializingIds((prev) => { const next = new Set(prev); next.delete(scenarioId); return next; });
    }
  }

  async function handleRun(scenarioId: string) {
    const epoch = requestEpochRef.current;
    try {
      const res = await api.runProactive(scenarioId);
      if (requestEpochRef.current !== epoch) return;
      const runId = res.run_id;
      setRunningScenarios((prev) => ({ ...prev, [scenarioId]: runId }));

      const interval = setInterval(async () => {
        if (requestEpochRef.current !== epoch) {
          clearInterval(interval);
          delete pollIntervals.current[scenarioId];
          return;
        }
        try {
          const run = await api.getRun(runId);
          if (requestEpochRef.current !== epoch) { clearInterval(interval); return; }
          setRunStatuses((prev) => ({ ...prev, [scenarioId]: run }));
          if (run.status !== "pending" && run.status !== "running") {
            clearInterval(interval);
            delete pollIntervals.current[scenarioId];
            setRunningScenarios((prev) => {
              const next = { ...prev };
              delete next[scenarioId];
              return next;
            });
            const updated = await api.listProactiveScenarios({ agent_id: currentAgentRef.current });
            if (requestEpochRef.current !== epoch) return;
            setScenarios(updated.items);
          }
        } catch {
          clearInterval(interval);
          delete pollIntervals.current[scenarioId];
          setRunningScenarios((prev) => {
            const next = { ...prev };
            delete next[scenarioId];
            return next;
          });
        }
      }, 3000);
      pollIntervals.current[scenarioId] = interval;
    } catch (e) {
      if (e instanceof ApiError) {
        setError(`Run failed: ${JSON.stringify(e.body)}`);
      }
    }
  }

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="h-12 animate-pulse rounded-lg bg-card/50" />
        <div className="h-64 animate-pulse rounded-lg bg-card/50" />
      </div>
    );
  }

  if (agents.length === 0) {
    return (
      <EmptyState
        icon={Bot}
        title="No agents found"
        description="Register an agent and ingest some traces first."
      />
    );
  }

  return (
    <div className="space-y-6">
      {/* Agent selector + generate */}
      <Card className="bg-card/50">
        <CardContent className="flex items-end gap-3 p-4">
          <div className="flex-1">
            <label className="mb-1 block text-[11px] font-medium text-muted-foreground">
              Agent
            </label>
            <select
              value={selectedAgent}
              onChange={(e) => setSelectedAgent(e.target.value)}
              className="h-8 w-full rounded-md border border-input bg-background px-3 text-[12px]"
            >
              {agents.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </select>
          </div>
          <Button
            size="sm"
            onClick={handleGenerate}
            disabled={generating || !selectedAgent}
            className="h-8"
          >
            {generating ? (
              <>
                <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" />
                Generating...
              </>
            ) : (
              <>
                <Sparkles className="mr-2 h-3.5 w-3.5" />
                Generate scenarios
              </>
            )}
          </Button>
        </CardContent>
      </Card>

      {/* Evidence warnings */}
      {warnings.length > 0 && (
        <Card className="border-amber-200 bg-amber-50/50">
          <CardContent className="p-4">
            <div className="flex items-start gap-2">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-500" />
              <div>
                <p className="text-[13px] font-medium text-amber-700">
                  Evidence warnings
                </p>
                {warnings.map((w, i) => (
                  <p key={i} className="text-[12px] text-amber-600">
                    {w}
                  </p>
                ))}
              </div>
            </div>
          </CardContent>
        </Card>
      )}

      {error && (
        <Card className="border-red-200 bg-red-50/50">
          <CardContent className="p-4">
            <p className="text-[13px] text-red-600">{error}</p>
          </CardContent>
        </Card>
      )}

      {/* Recent batches */}
      {batches.length > 0 && (
        <div>
          <p className="mb-2 text-[12px] font-medium text-muted-foreground">
            Recent generation batches
          </p>
          <div className="flex gap-2 overflow-x-auto pb-1">
            {batches.slice(0, 5).map((b) => (
              <div
                key={b.id}
                className="shrink-0 rounded-lg border bg-card/50 px-3 py-2 text-[11px]"
              >
                <p className="font-medium">{b.total_scenarios} scenarios</p>
                <p className="text-muted-foreground">
                  {b.generation_mode} · {new Date(b.created_at).toLocaleDateString()}
                </p>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Scenarios */}
      {scenarios.length === 0 ? (
        <EmptyState
          icon={Sparkles}
          title="No proactive scenarios yet"
          description="Select an agent and generate scenarios to proactively test high-risk changes."
        />
      ) : (
        <div className="space-y-3">
          <p className="text-[12px] text-muted-foreground">
            {scenarios.length} scenario{scenarios.length !== 1 && "s"}
          </p>
          {scenarios.map((s) => (
            <ScenarioCard
              key={s.id}
              scenario={s}
              onMaterialize={handleMaterialize}
              onRun={handleRun}
              materializeError={materializeErrors[s.id]}
              isMaterializing={materializingIds.has(s.id)}
              isRunning={!!runningScenarios[s.id]}
              runStatus={runStatuses[s.id]}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function ScenarioCard({
  scenario,
  onMaterialize,
  onRun,
  materializeError,
  isMaterializing,
  isRunning,
  runStatus,
}: {
  scenario: ProactiveScenario;
  onMaterialize: (id: string) => void;
  onRun: (id: string) => void;
  materializeError?: string;
  isMaterializing: boolean;
  isRunning: boolean;
  runStatus?: TestRun;
}) {
  const SourceIcon = SOURCE_ICONS[scenario.source_types[0]] || Sparkles;
  const isMaterializable =
    (scenario.status === "generated" || scenario.status === "accepted") &&
    scenario.draft_case_summary.has_captured_state;
  const isNotMaterializableWithReason =
    (scenario.status === "generated" || scenario.status === "accepted") &&
    !scenario.draft_case_summary.has_captured_state;
  const canRun = scenario.materialized_case_id !== null && !isRunning;
  const canCompare = scenario.baseline_trace_ids.length >= 2;

  return (
    <Card className="bg-card/50">
      <CardContent className="p-4">
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <SourceIcon className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
              <Link
                href={`/dashboard/proactive/${scenario.id}`}
                className="text-[13px] font-medium hover:underline"
              >
                {scenario.title}
              </Link>
            </div>
            <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
              <span
                className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                  PRIORITY_COLORS[scenario.priority] || PRIORITY_COLORS.medium
                }`}
              >
                {scenario.priority}
              </span>
              <span
                className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                  STATUS_COLORS[scenario.status] || STATUS_COLORS.generated
                }`}
              >
                {scenario.status}
              </span>
              {scenario.source_types.map((st) => (
                <span
                  key={st}
                  className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600"
                >
                  {st.replace(/_/g, " ")}
                </span>
              ))}
              <span className="text-[10px] tabular-nums text-muted-foreground">
                risk: {(scenario.risk_score * 100).toFixed(0)}%
              </span>
            </div>
            <p className="mt-1 line-clamp-2 text-[12px] text-muted-foreground">
              {scenario.rationale}
            </p>
            <div className="mt-2 flex gap-4 text-[11px] text-muted-foreground">
              <span>{scenario.baseline_trace_ids.length} baseline trace(s)</span>
              {scenario.materialized_case_id && <span>Materialized</span>}
              {scenario.last_run_id && <span>Has run</span>}
              <span>{new Date(scenario.created_at).toLocaleDateString()}</span>
            </div>

            {/* Non-materializable reason */}
            {isNotMaterializableWithReason && (
              <p className="mt-2 text-[11px] text-amber-600">
                This scenario cannot be materialized: it lacks captured state for replay.
                It is useful for comparison and manual investigation.
              </p>
            )}

            {/* Materialize error */}
            {materializeError && (
              <p className="mt-2 text-[11px] text-red-600">
                {materializeError}
              </p>
            )}

            {/* Run status inline */}
            {isRunning && (
              <div className="mt-2 flex items-center gap-2 text-[11px] text-blue-600">
                <Loader2 className="h-3 w-3 animate-spin" />
                Running...
                {runStatus && (
                  <span>
                    ({runStatus.passed}P / {runStatus.failed}F / {runStatus.errors}E)
                  </span>
                )}
              </div>
            )}
            {!isRunning && runStatus && (runStatus.status === "passed" || runStatus.status === "failed" || runStatus.status === "error") && (
              <div className={`mt-2 flex items-center gap-2 text-[11px] ${
                runStatus.status === "passed" ? "text-emerald-600" : "text-red-600"
              }`}>
                {runStatus.status === "passed" ? "Passed" : `Failed (${runStatus.failed}F / ${runStatus.errors}E)`}
                {" · "}
                <Link href={`/dashboard/tests/runs/${runStatus.id}`} className="underline">
                  View results
                </Link>
              </div>
            )}
          </div>
          <div className="flex shrink-0 flex-col gap-1.5">
            <Link href={`/dashboard/proactive/${scenario.id}`}>
              <Button variant="outline" size="sm" className="h-7 w-full text-[11px]">
                Details
              </Button>
            </Link>
            {isMaterializable && (
              <Button
                variant="outline"
                size="sm"
                className="h-7 w-full text-[11px]"
                onClick={() => onMaterialize(scenario.id)}
                disabled={isMaterializing}
              >
                {isMaterializing ? <Loader2 className="mr-1 h-3 w-3 animate-spin" /> : null}
                Materialize
              </Button>
            )}
            {canRun && (
              <Button
                variant="outline"
                size="sm"
                className="h-7 w-full text-[11px]"
                onClick={() => onRun(scenario.id)}
              >
                <Play className="mr-1 h-3 w-3" />
                Run
              </Button>
            )}
            {canCompare && (
              <Link
                href={`/dashboard/traces/compare?left=${scenario.baseline_trace_ids[0]}&right=${scenario.baseline_trace_ids[1]}&scenario=${scenario.id}`}
              >
                <Button variant="outline" size="sm" className="h-7 w-full text-[11px]">
                  Compare
                </Button>
              </Link>
            )}
            {scenario.last_run_id && !isRunning && (
              <Link href={`/dashboard/tests/runs/${scenario.last_run_id}`}>
                <Button variant="outline" size="sm" className="h-7 w-full text-[11px]">
                  View run
                </Button>
              </Link>
            )}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
