"use client";

import { useEffect, useRef, useState } from "react";
import { useSearchParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Clock,
  DollarSign,
  Wrench,
  Brain,
  XCircle,
  Equal,
  Loader2,
} from "lucide-react";
import Link from "next/link";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { StatusBadge } from "@/components/status-badge";
import { Input } from "@/components/ui/input";
import type { TraceDetail, ToolCall, LLMCall, ProactiveScenario } from "@/types/api";

export default function TraceComparePage() {
  const searchParams = useSearchParams();
  const router = useRouter();

  const scenarioId = searchParams.get("scenario") || "";
  const [leftId, setLeftId] = useState(searchParams.get("left") || "");
  const [rightId, setRightId] = useState(searchParams.get("right") || "");
  const [leftTrace, setLeftTrace] = useState<TraceDetail | null>(null);
  const [rightTrace, setRightTrace] = useState<TraceDetail | null>(null);
  const [scenario, setScenario] = useState<ProactiveScenario | null>(null);
  const [loading, setLoading] = useState(false);
  const compareEpochRef = useRef(0);

  // Load scenario context if provided
  useEffect(() => {
    if (!scenarioId) return;
    api
      .getProactiveScenario(scenarioId)
      .then((s) => {
        setScenario(s);
        // Autofill trace IDs from baseline traces if not already set
        if (!leftId && s.baseline_trace_ids.length >= 1) {
          setLeftId(s.baseline_trace_ids[0]);
        }
        if (!rightId && s.baseline_trace_ids.length >= 2) {
          setRightId(s.baseline_trace_ids[1]);
        }
      })
      .catch(() => {});
  }, [scenarioId]); // eslint-disable-line react-hooks/exhaustive-deps

  async function handleCompare() {
    if (!leftId || !rightId) return;
    const epoch = ++compareEpochRef.current;
    setLoading(true);
    setLeftTrace(null);
    setRightTrace(null);
    try {
      const [l, r] = await Promise.all([
        api.getTrace(leftId),
        api.getTrace(rightId),
      ]);
      // Discard if a newer compare was triggered while this was in-flight
      if (compareEpochRef.current !== epoch) return;
      setLeftTrace(l);
      setRightTrace(r);
    } catch {
      // Traces cleared above, so stale results are never shown
    } finally {
      if (compareEpochRef.current === epoch) setLoading(false);
    }
  }

  // Auto-load if params provided
  useEffect(() => {
    if (leftId && rightId) handleCompare();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Button
          variant="ghost"
          size="sm"
          onClick={() => router.push("/dashboard/traces")}
          className="h-7 px-2"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
        </Button>
        <h2 className="text-[15px] font-semibold">Compare traces</h2>
      </div>

      {/* Scenario context card */}
      {scenario && (
        <Card className="border-indigo-200 bg-indigo-50/30">
          <CardContent className="p-4">
            <div className="flex items-start justify-between">
              <div>
                <p className="text-[13px] font-medium text-indigo-700">
                  Proactive scenario context
                </p>
                <p className="mt-0.5 text-[12px] font-medium">{scenario.title}</p>
                <p className="mt-1 text-[12px] text-muted-foreground">
                  {scenario.rationale}
                </p>
                <div className="mt-2 flex gap-1.5">
                  {scenario.source_types.map((st) => (
                    <span
                      key={st}
                      className="rounded bg-indigo-100 px-1.5 py-0.5 text-[10px] text-indigo-600"
                    >
                      {st.replace(/_/g, " ")}
                    </span>
                  ))}
                </div>
                {scenario.baseline_trace_ids.length > 0 && (
                  <div className="mt-2">
                    <p className="text-[10px] font-medium text-muted-foreground">
                      Baseline traces: {scenario.baseline_trace_ids.join(", ")}
                    </p>
                  </div>
                )}
                {scenario.baseline_trace_ids.length < 2 && (
                  <p className="mt-1 text-[11px] text-amber-600">
                    This scenario has only {scenario.baseline_trace_ids.length} baseline trace(s).
                    Comparison needs at least 2 traces.
                  </p>
                )}
                <div className="mt-2 flex gap-3 text-[11px]">
                  {scenario.materialized_case_id && (
                    <span className="text-muted-foreground">
                      Materialized
                    </span>
                  )}
                  {scenario.last_run_id && (
                    <Link
                      href={`/dashboard/tests/runs/${scenario.last_run_id}`}
                      className="text-primary hover:underline"
                    >
                      View run
                    </Link>
                  )}
                </div>
              </div>
              <Link href={`/dashboard/proactive/${scenario.id}`}>
                <Button variant="outline" size="sm" className="h-7 text-[11px]">
                  View scenario
                </Button>
              </Link>
            </div>
          </CardContent>
        </Card>
      )}

      {/* Input */}
      <Card className="bg-card/50">
        <CardContent className="flex items-end gap-3 p-4">
          <div className="flex-1">
            <label className="mb-1 block text-[11px] font-medium text-muted-foreground">
              Trace A
            </label>
            <Input
              value={leftId}
              onChange={(e) => setLeftId(e.target.value)}
              placeholder="Trace ID (left side)"
              className="h-8 text-[12px]"
            />
          </div>
          <div className="flex-1">
            <label className="mb-1 block text-[11px] font-medium text-muted-foreground">
              Trace B
            </label>
            <Input
              value={rightId}
              onChange={(e) => setRightId(e.target.value)}
              placeholder="Trace ID (right side)"
              className="h-8 text-[12px]"
            />
          </div>
          <Button
            size="sm"
            onClick={handleCompare}
            disabled={!leftId || !rightId || loading}
            className="h-8"
          >
            {loading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              "Compare"
            )}
          </Button>
        </CardContent>
      </Card>

      {leftTrace && rightTrace && (
        <ComparisonView left={leftTrace} right={rightTrace} />
      )}
    </div>
  );
}

function ComparisonView({
  left,
  right,
}: {
  left: TraceDetail;
  right: TraceDetail;
}) {
  const metrics = [
    {
      label: "Status",
      left: left.status,
      right: right.status,
      format: (v: string) => v,
    },
    {
      label: "Duration",
      left: left.duration_ms,
      right: right.duration_ms,
      format: (v: number) => `${(v / 1000).toFixed(2)}s`,
      lowerBetter: true,
    },
    {
      label: "Cost",
      left: left.total_cost_usd,
      right: right.total_cost_usd,
      format: (v: number) => `$${v.toFixed(4)}`,
      lowerBetter: true,
    },
    {
      label: "Tokens",
      left: left.total_tokens,
      right: right.total_tokens,
      format: (v: number) => v.toLocaleString(),
      lowerBetter: true,
    },
    {
      label: "Tool calls",
      left: left.tool_call_count,
      right: right.tool_call_count,
      format: (v: number) => String(v),
    },
    {
      label: "LLM calls",
      left: left.llm_call_count,
      right: right.llm_call_count,
      format: (v: number) => String(v),
    },
  ];

  return (
    <div className="space-y-6">
      {/* Metrics comparison */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-[14px]">Metrics</CardTitle>
        </CardHeader>
        <CardContent className="pt-0">
          <div className="space-y-2">
            {metrics.map((m) => {
              const leftVal = m.left;
              const rightVal = m.right;
              const same = leftVal === rightVal;
              const leftBetter = m.lowerBetter
                ? leftVal < rightVal
                : leftVal > rightVal;

              return (
                <div
                  key={m.label}
                  className="grid grid-cols-[1fr_100px_1fr] items-center gap-4"
                >
                  <div className="text-right">
                    <span
                      className={`text-[13px] tabular-nums ${
                        !same && leftBetter
                          ? "font-semibold text-emerald-600"
                          : !same && !leftBetter
                            ? "text-red-500"
                            : ""
                      }`}
                    >
                      {m.format(leftVal as never)}
                    </span>
                  </div>
                  <div className="text-center">
                    <span className="text-[11px] font-medium text-muted-foreground">
                      {m.label}
                    </span>
                  </div>
                  <div>
                    <span
                      className={`text-[13px] tabular-nums ${
                        !same && !leftBetter
                          ? "font-semibold text-emerald-600"
                          : !same && leftBetter
                            ? "text-red-500"
                            : ""
                      }`}
                    >
                      {m.format(rightVal as never)}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>
        </CardContent>
      </Card>

      {/* Tool call diff */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-[14px]">Tool calls</CardTitle>
        </CardHeader>
        <CardContent className="pt-0">
          <div className="grid grid-cols-2 gap-4">
            <div className="space-y-1.5">
              <p className="text-[11px] font-medium text-muted-foreground">
                Trace A ({left.tool_calls.length})
              </p>
              {left.tool_calls.map((tc, i) => (
                <ToolCallRow key={i} tc={tc} />
              ))}
            </div>
            <div className="space-y-1.5">
              <p className="text-[11px] font-medium text-muted-foreground">
                Trace B ({right.tool_calls.length})
              </p>
              {right.tool_calls.map((tc, i) => (
                <ToolCallRow key={i} tc={tc} />
              ))}
            </div>
          </div>
        </CardContent>
      </Card>

      {/* LLM call diff */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-[14px]">LLM calls</CardTitle>
        </CardHeader>
        <CardContent className="pt-0">
          <div className="grid grid-cols-2 gap-4">
            <div className="space-y-1.5">
              <p className="text-[11px] font-medium text-muted-foreground">
                Trace A ({left.llm_calls.length})
              </p>
              {left.llm_calls.map((lc, i) => (
                <LLMCallRow key={i} lc={lc} />
              ))}
            </div>
            <div className="space-y-1.5">
              <p className="text-[11px] font-medium text-muted-foreground">
                Trace B ({right.llm_calls.length})
              </p>
              {right.llm_calls.map((lc, i) => (
                <LLMCallRow key={i} lc={lc} />
              ))}
            </div>
          </div>
        </CardContent>
      </Card>

      {/* I/O comparison */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-[14px]">Input / Output</CardTitle>
        </CardHeader>
        <CardContent className="pt-0">
          <div className="grid grid-cols-2 gap-4">
            <div>
              <p className="mb-1 text-[11px] font-medium text-muted-foreground">
                Trace A
              </p>
              <div className="rounded-lg bg-muted/50 p-3">
                <p className="text-[11px] font-medium text-muted-foreground">
                  Input
                </p>
                <p className="mt-0.5 text-[12px]">
                  {left.input_preview || "—"}
                </p>
                <p className="mt-2 text-[11px] font-medium text-muted-foreground">
                  Output
                </p>
                <p className="mt-0.5 text-[12px]">
                  {left.output_preview || "—"}
                </p>
              </div>
            </div>
            <div>
              <p className="mb-1 text-[11px] font-medium text-muted-foreground">
                Trace B
              </p>
              <div className="rounded-lg bg-muted/50 p-3">
                <p className="text-[11px] font-medium text-muted-foreground">
                  Input
                </p>
                <p className="mt-0.5 text-[12px]">
                  {right.input_preview || "—"}
                </p>
                <p className="mt-2 text-[11px] font-medium text-muted-foreground">
                  Output
                </p>
                <p className="mt-0.5 text-[12px]">
                  {right.output_preview || "—"}
                </p>
              </div>
            </div>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function ToolCallRow({ tc }: { tc: ToolCall }) {
  return (
    <div className="flex items-center gap-2 rounded-lg bg-muted/40 px-3 py-1.5">
      <Wrench className="h-3 w-3 shrink-0 text-muted-foreground" />
      <span className="flex-1 truncate font-mono text-[11px]">
        {tc.tool_name}
      </span>
      <StatusBadge
        status={tc.status_code < 400 ? "ok" : "error"}
      />
      <span className="text-[10px] tabular-nums text-muted-foreground">
        {tc.latency_ms}ms
      </span>
    </div>
  );
}

function LLMCallRow({ lc }: { lc: LLMCall }) {
  return (
    <div className="flex items-center gap-2 rounded-lg bg-muted/40 px-3 py-1.5">
      <Brain className="h-3 w-3 shrink-0 text-muted-foreground" />
      <span className="flex-1 truncate font-mono text-[11px]">
        {lc.model}
      </span>
      <span className="text-[10px] tabular-nums text-muted-foreground">
        {lc.total_tokens.toLocaleString()} tok
      </span>
      <span className="text-[10px] tabular-nums text-muted-foreground">
        ${lc.cost_usd.toFixed(4)}
      </span>
    </div>
  );
}
