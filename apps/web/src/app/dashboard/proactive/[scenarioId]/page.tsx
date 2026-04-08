"use client";

import { useEffect, useRef, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import {
  ArrowLeft,
  ExternalLink,
  Loader2,
  Play,
  Sparkles,
} from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/empty-state";
import type { ProactiveScenario, TestRun } from "@/types/api";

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

export default function ScenarioDetailPage() {
  const params = useParams<{ scenarioId: string }>();
  const router = useRouter();
  const [scenario, setScenario] = useState<ProactiveScenario | null>(null);
  const [loading, setLoading] = useState(true);
  const [actionLoading, setActionLoading] = useState(false);
  const [materializeError, setMaterializeError] = useState("");
  const [runStatus, setRunStatus] = useState<TestRun | null>(null);
  const [isRunning, setIsRunning] = useState(false);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    if (!params.scenarioId) return;
    api
      .getProactiveScenario(params.scenarioId)
      .then(setScenario)
      .catch(() => {})
      .finally(() => setLoading(false));
    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [params.scenarioId]);

  async function handleMaterialize() {
    if (!scenario) return;
    setActionLoading(true);
    setMaterializeError("");
    try {
      await api.materializeProactive(scenario.id);
      const updated = await api.getProactiveScenario(scenario.id);
      setScenario(updated);
    } catch (e) {
      // Surface all errors inline, not just 422
      if (e instanceof ApiError) {
        const detail = (e.body as Record<string, string>)?.detail
          || `Materialize failed (${e.status})`;
        setMaterializeError(detail);
      } else {
        setMaterializeError(`Materialize failed: ${String(e)}`);
      }
    } finally {
      setActionLoading(false);
    }
  }

  async function handleRun() {
    if (!scenario) return;
    // Prevent polling overlap: if already running, don't start another
    if (pollRef.current) return;
    setActionLoading(true);
    setRunStatus(null);
    setMaterializeError("");
    try {
      const res = await api.runProactive(scenario.id);
      // If backend says already running, just start polling that run
      const runId = res.run_id;
      setIsRunning(true);
      const updated = await api.getProactiveScenario(scenario.id);
      setScenario(updated);

      const interval = setInterval(async () => {
        try {
          const run = await api.getRun(runId);
          setRunStatus(run);
          if (run.status !== "pending" && run.status !== "running") {
            clearInterval(interval);
            pollRef.current = null;
            setIsRunning(false);
          }
        } catch {
          clearInterval(interval);
          pollRef.current = null;
          setIsRunning(false);
        }
      }, 3000);
      pollRef.current = interval;
    } catch (e) {
      // Surface ALL API errors inline, not just 422
      const msg = e instanceof ApiError
        ? `Run failed (${e.status}): ${JSON.stringify(e.body)}`
        : `Run failed: ${String(e)}`;
      setMaterializeError(msg);
    } finally {
      setActionLoading(false);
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

  if (!scenario) {
    return (
      <EmptyState
        icon={Sparkles}
        title="Scenario not found"
        description="This scenario doesn't exist or you don't have access."
      />
    );
  }

  const canMaterialize =
    (scenario.status === "generated" || scenario.status === "accepted") &&
    scenario.draft_case_summary.has_captured_state;
  const isNotMaterializable =
    (scenario.status === "generated" || scenario.status === "accepted") &&
    !scenario.draft_case_summary.has_captured_state;
  const canRun = scenario.materialized_case_id !== null && !isRunning;
  const canCompare = scenario.baseline_trace_ids.length >= 2;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => router.push("/dashboard/proactive")}
            className="h-7 px-2"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
          </Button>
          <div>
            <h2 className="text-[15px] font-semibold">{scenario.title}</h2>
            <div className="mt-1 flex items-center gap-2">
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
              <span className="text-[11px] tabular-nums text-muted-foreground">
                risk: {(scenario.risk_score * 100).toFixed(0)}%
              </span>
            </div>
          </div>
        </div>
        <div className="flex gap-2">
          {canMaterialize && (
            <Button variant="outline" size="sm" onClick={handleMaterialize} disabled={actionLoading}>
              {actionLoading ? <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" /> : null}
              Materialize
            </Button>
          )}
          {canRun && (
            <Button variant="outline" size="sm" onClick={handleRun} disabled={actionLoading}>
              <Play className="mr-2 h-3.5 w-3.5" />
              Run
            </Button>
          )}
          {canCompare && (
            <Link href={`/dashboard/traces/compare?left=${scenario.baseline_trace_ids[0]}&right=${scenario.baseline_trace_ids[1]}&scenario=${scenario.id}`}>
              <Button variant="outline" size="sm">Compare baselines</Button>
            </Link>
          )}
        </div>
      </div>

      {/* Non-materializable notice */}
      {isNotMaterializable && (
        <Card className="border-amber-200 bg-amber-50/50">
          <CardContent className="p-4">
            <p className="text-[13px] text-amber-700">
              This scenario cannot be materialized into a test case because it lacks
              captured state for replay. It is useful for comparison and manual investigation.
            </p>
          </CardContent>
        </Card>
      )}

      {/* Materialize/run error */}
      {materializeError && (
        <Card className="border-red-200 bg-red-50/50">
          <CardContent className="p-4">
            <p className="text-[13px] text-red-600">{materializeError}</p>
          </CardContent>
        </Card>
      )}

      {/* Run status */}
      {isRunning && (
        <Card className="border-blue-200 bg-blue-50/50">
          <CardContent className="flex items-center gap-3 p-4">
            <Loader2 className="h-4 w-4 animate-spin text-blue-500" />
            <div>
              <p className="text-[13px] font-medium">Running proactive scenario...</p>
              {runStatus && (
                <p className="text-[12px] text-muted-foreground">
                  {runStatus.passed} passed · {runStatus.failed} failed · {runStatus.errors} errors
                </p>
              )}
            </div>
          </CardContent>
        </Card>
      )}
      {!isRunning && runStatus && (runStatus.status === "passed" || runStatus.status === "failed" || runStatus.status === "error") && (
        <Card className={runStatus.status === "passed" ? "border-emerald-200 bg-emerald-50/50" : "border-red-200 bg-red-50/50"}>
          <CardContent className="flex items-center justify-between p-4">
            <div>
              <p className="text-[13px] font-medium">
                {runStatus.status === "passed" ? "Proactive run passed" : "Proactive run failed"}
              </p>
              <p className="text-[12px] text-muted-foreground">
                {runStatus.passed} passed · {runStatus.failed} failed · {runStatus.errors} errors
                {runStatus.duration_ms > 0 && ` · ${(runStatus.duration_ms / 1000).toFixed(1)}s`}
              </p>
            </div>
            <Link href={`/dashboard/tests/runs/${runStatus.id}`}>
              <Button variant="outline" size="sm" className="h-7 text-[12px]">View results</Button>
            </Link>
          </CardContent>
        </Card>
      )}

      {/* Rationale */}
      <Card>
        <CardHeader className="pb-3"><CardTitle className="text-[14px]">Rationale</CardTitle></CardHeader>
        <CardContent className="pt-0">
          <p className="text-[13px] leading-relaxed">{scenario.rationale}</p>
        </CardContent>
      </Card>

      {/* Source types + description */}
      <Card>
        <CardHeader className="pb-3"><CardTitle className="text-[14px]">Details</CardTitle></CardHeader>
        <CardContent className="space-y-3 pt-0">
          <div>
            <p className="text-[11px] font-medium text-muted-foreground">Source types</p>
            <div className="mt-1 flex gap-1.5">
              {scenario.source_types.map((st) => (
                <span key={st} className="rounded bg-slate-100 px-2 py-0.5 text-[11px] text-slate-600">
                  {st.replace(/_/g, " ")}
                </span>
              ))}
            </div>
          </div>
          {scenario.description && (
            <div>
              <p className="text-[11px] font-medium text-muted-foreground">Description</p>
              <p className="mt-0.5 text-[12px]">{scenario.description}</p>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Evidence refs */}
      <EvidenceSection evidence={scenario.evidence_refs} />

      {/* Baseline traces */}
      {scenario.baseline_trace_ids.length > 0 && (
        <Card>
          <CardHeader className="pb-3"><CardTitle className="text-[14px]">Baseline traces</CardTitle></CardHeader>
          <CardContent className="pt-0">
            <div className="space-y-1">
              {scenario.baseline_trace_ids.map((tid) => (
                <Link key={tid} href={`/dashboard/traces/${tid}`} className="flex items-center gap-2 rounded-lg bg-muted/40 px-3 py-1.5 text-[12px] font-mono hover:bg-muted/60">
                  {tid}
                  <ExternalLink className="h-3 w-3 text-muted-foreground" />
                </Link>
              ))}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Links */}
      <Card>
        <CardHeader className="pb-3"><CardTitle className="text-[14px]">Links</CardTitle></CardHeader>
        <CardContent className="space-y-2 pt-0">
          {scenario.materialized_case_id && (
            <p className="text-[12px]">
              <span className="text-muted-foreground">Materialized case: </span>
              <span className="font-mono">{scenario.materialized_case_id}</span>
            </p>
          )}
          {scenario.last_run_id && (
            <p className="text-[12px]">
              <span className="text-muted-foreground">Last run: </span>
              <Link href={`/dashboard/tests/runs/${scenario.last_run_id}`} className="font-mono text-primary hover:underline">
                {scenario.last_run_id}
              </Link>
            </p>
          )}
          {!scenario.materialized_case_id && !scenario.last_run_id && (
            <p className="text-[12px] text-muted-foreground">No materialization or runs yet.</p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function EvidenceSection({ evidence }: { evidence: Record<string, unknown> }) {
  if (!evidence || Object.keys(evidence).length === 0) return null;

  const knownKeys = [
    { key: "fault_taxonomy", title: "Fault taxonomy" },
    { key: "issues", title: "Related issues" },
    { key: "coverage", title: "Coverage analysis" },
    { key: "contract", title: "Contract context" },
    { key: "change_categories", title: "Change categories" },
    { key: "baseline_traces", title: "Baseline traces" },
  ];

  return (
    <Card>
      <CardHeader className="pb-3"><CardTitle className="text-[14px]">Evidence</CardTitle></CardHeader>
      <CardContent className="space-y-3 pt-0">
        {knownKeys.map(({ key, title }) =>
          evidence[key] ? <EvidenceBlock key={key} title={title} data={evidence[key]} /> : null,
        )}
        {typeof evidence.fallback_reason === "string" && (
          <div>
            <p className="text-[11px] font-medium text-muted-foreground">Fallback reason</p>
            <p className="mt-0.5 text-[12px] text-amber-600">{evidence.fallback_reason}</p>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function EvidenceBlock({ title, data }: { title: string; data: unknown }) {
  return (
    <div>
      <p className="text-[11px] font-medium text-muted-foreground">{title}</p>
      <pre className="mt-1 max-h-48 overflow-auto rounded-lg bg-muted/40 p-3 text-[11px] leading-relaxed">
        {JSON.stringify(data, null, 2)}
      </pre>
    </div>
  );
}
