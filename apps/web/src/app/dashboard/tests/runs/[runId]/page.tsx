"use client";

import { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, CheckCircle2, XCircle, AlertCircle, Zap } from "lucide-react";
import { api } from "@/lib/api";
import { StatusBadge } from "@/components/status-badge";
import { StatCard } from "@/components/stat-card";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { TestRun, TestResult } from "@/types/api";

export default function TestRunPage() {
  const params = useParams<{ runId: string }>();
  const router = useRouter();
  const [run, setRun] = useState<TestRun | null>(null);
  const [results, setResults] = useState<TestResult[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!params.runId) return;
    Promise.all([
      api.getRun(params.runId),
      api.getRunResults(params.runId),
    ])
      .then(([r, res]) => {
        setRun(r);
        setResults(res.items);
      })
      .finally(() => setLoading(false));
  }, [params.runId]);

  if (loading) {
    return <div className="h-64 animate-pulse rounded-lg bg-card/50" />;
  }

  if (!run) {
    return <p className="text-sm text-muted-foreground">Run not found.</p>;
  }

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Button
          variant="ghost"
          size="sm"
          onClick={() => router.push("/dashboard/tests")}
          className="h-7 px-2"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
        </Button>
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-semibold">Test Run</h2>
            <StatusBadge status={run.status} />
          </div>
          <p className="text-[11px] text-muted-foreground">
            Triggered {run.trigger} · {run.duration_ms}ms
          </p>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <StatCard label="Total" value={run.total_cases} />
        <StatCard label="Passed" value={run.passed} />
        <StatCard label="Failed" value={run.failed} />
        <StatCard label="Duration" value={`${run.duration_ms}ms`} />
      </div>

      {/* Results */}
      <div className="space-y-3">
        {results.map((result) => (
          <Card
            key={result.id}
            className={
              result.status === "passed"
                ? "border-emerald-500/20 bg-card/50"
                : "border-red-500/20 bg-card/50"
            }
          >
            <CardHeader className="pb-2 pt-3 px-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  {result.status === "passed" ? (
                    <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                  ) : (
                    <XCircle className="h-4 w-4 text-red-400" />
                  )}
                  <CardTitle className="text-xs font-medium">
                    Test Case
                  </CardTitle>
                  <StatusBadge status={result.status} />
                </div>
                <span className="text-[11px] tabular-nums text-muted-foreground">
                  {result.duration_ms}ms
                </span>
              </div>
            </CardHeader>
            <CardContent className="space-y-3 px-4 pb-3">
              {/* Assertions */}
              <div className="space-y-1">
                <p className="text-[10px] uppercase tracking-wider text-muted-foreground">
                  Assertions
                </p>
                {result.assertion_results.map((a, i) => (
                  <div
                    key={i}
                    className="flex items-start gap-2 text-xs"
                  >
                    {a.passed ? (
                      <CheckCircle2 className="mt-0.5 h-3 w-3 shrink-0 text-emerald-400" />
                    ) : (
                      <XCircle className="mt-0.5 h-3 w-3 shrink-0 text-red-400" />
                    )}
                    <div>
                      <span className="font-medium">{a.name}</span>
                      <span className="ml-1.5 text-muted-foreground">
                        {a.description}
                      </span>
                      {!a.passed && (
                        <p className="mt-0.5 font-mono text-[11px] text-red-400">
                          expected={a.expected} actual={a.actual}
                        </p>
                      )}
                    </div>
                  </div>
                ))}
              </div>

              {/* Replay Steps */}
              {result.replay_log.length > 0 && (
                <div className="space-y-1">
                  <p className="text-[10px] uppercase tracking-wider text-muted-foreground">
                    Replay Steps
                  </p>
                  {result.replay_log.map((step) => (
                    <div
                      key={step.step}
                      className="flex items-center gap-2 rounded bg-black/10 px-2.5 py-1.5 text-xs"
                    >
                      <span className="w-5 shrink-0 text-[11px] tabular-nums text-muted-foreground">
                        #{step.step}
                      </span>
                      <span className="flex-1 font-mono text-[11px]">
                        {step.tool_name}
                      </span>
                      <StatusBadge
                        status={step.decision_matches !== false ? "ok" : "error"}
                      />
                      {step.tool_status_code != null && (
                        <span className="text-[11px] tabular-nums text-muted-foreground">
                          → {step.tool_status_code}
                        </span>
                      )}
                      {step.was_faulted ? (
                        <span className="flex items-center gap-1 text-[11px] text-amber-600">
                          <Zap className="h-3 w-3" />
                          {step.fault_type}
                        </span>
                      ) : null}
                    </div>
                  ))}
                </div>
              )}

              {result.error_message && (
                <div className="flex items-start gap-2 rounded bg-red-500/10 p-2 text-xs text-red-400">
                  <AlertCircle className="mt-0.5 h-3 w-3 shrink-0" />
                  {result.error_message}
                </div>
              )}
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
