"use client";

import { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  CheckCircle2,
  Clock,
  FlaskConical,
  Play,
  XCircle,
  AlertTriangle,
  Loader2,
  Wrench,
  Zap,
} from "lucide-react";
import Link from "next/link";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { StatusBadge } from "@/components/status-badge";
import { EmptyState } from "@/components/empty-state";
import type { TestSuite, TestCase, TestRun } from "@/types/api";

export default function SuiteDetailPage() {
  const params = useParams<{ suiteId: string }>();
  const router = useRouter();
  const [suite, setSuite] = useState<(TestSuite & { cases: TestCase[] }) | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [lastRun, setLastRun] = useState<TestRun | null>(null);
  const [pollId, setPollId] = useState<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    if (!params.suiteId) return;
    api
      .getSuite(params.suiteId)
      .then(setSuite)
      .catch(() => {})
      .finally(() => setLoading(false));

    return () => {
      if (pollId) clearInterval(pollId);
    };
  }, [params.suiteId]);

  async function handleRun() {
    if (!params.suiteId) return;
    setRunning(true);
    try {
      const run = await api.runSuite(params.suiteId);
      setLastRun(run);

      // Poll for completion
      const interval = setInterval(async () => {
        try {
          const updated = await api.getRun(run.id);
          setLastRun(updated);
          if (updated.status !== "pending" && updated.status !== "running") {
            clearInterval(interval);
            setRunning(false);
          }
        } catch {
          clearInterval(interval);
          setRunning(false);
        }
      }, 3000);
      setPollId(interval);
    } catch {
      setRunning(false);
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

  if (!suite) {
    return (
      <EmptyState
        icon={FlaskConical}
        title="Suite not found"
        description="This test suite doesn't exist or you don't have access."
      />
    );
  }

  const cases = suite.cases || [];

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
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
            <h2 className="text-[15px] font-semibold">{suite.name}</h2>
            <p className="text-[12px] text-muted-foreground">
              {suite.description || "No description"} ·{" "}
              {cases.length} test case{cases.length !== 1 && "s"}
            </p>
          </div>
        </div>
        <Button
          onClick={handleRun}
          disabled={running || cases.length === 0}
          size="sm"
        >
          {running ? (
            <>
              <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" />
              Running...
            </>
          ) : (
            <>
              <Play className="mr-2 h-3.5 w-3.5" />
              Run all tests
            </>
          )}
        </Button>
      </div>

      {/* Last run result */}
      {lastRun && (
        <Card
          className={
            lastRun.status === "passed"
              ? "border-emerald-200 bg-emerald-50/50"
              : lastRun.status === "running" || lastRun.status === "pending"
                ? "border-blue-200 bg-blue-50/50"
                : "border-red-200 bg-red-50/50"
          }
        >
          <CardContent className="flex items-center justify-between p-4">
            <div className="flex items-center gap-3">
              {lastRun.status === "running" || lastRun.status === "pending" ? (
                <Loader2 className="h-4 w-4 animate-spin text-blue-500" />
              ) : lastRun.status === "passed" ? (
                <CheckCircle2 className="h-4 w-4 text-emerald-500" />
              ) : (
                <XCircle className="h-4 w-4 text-red-500" />
              )}
              <div>
                <p className="text-[13px] font-medium">
                  {lastRun.status === "running"
                    ? "Tests running..."
                    : lastRun.status === "passed"
                      ? "All tests passed"
                      : `${lastRun.failed} test${lastRun.failed !== 1 ? "s" : ""} failed`}
                </p>
                <p className="text-[12px] text-muted-foreground">
                  {lastRun.passed} passed · {lastRun.failed} failed ·{" "}
                  {lastRun.errors} errors
                  {lastRun.duration_ms > 0 &&
                    ` · ${(lastRun.duration_ms / 1000).toFixed(1)}s`}
                </p>
              </div>
            </div>
            {lastRun.status !== "running" && lastRun.status !== "pending" && (
              <Link href={`/dashboard/tests/runs/${lastRun.id}`}>
                <Button variant="outline" size="sm" className="h-7 text-[12px]">
                  View results
                </Button>
              </Link>
            )}
          </CardContent>
        </Card>
      )}

      {/* Test cases */}
      {cases.length === 0 ? (
        <EmptyState
          icon={FlaskConical}
          title="No test cases"
          description="Tests are auto-compiled from production failures, or you can create them via the API."
        />
      ) : (
        <div className="space-y-3">
          <p className="text-[12px] text-muted-foreground">
            {cases.length} test case{cases.length !== 1 && "s"}
          </p>
          {cases.map((tc) => (
            <TestCaseCard key={tc.id} testCase={tc} />
          ))}
        </div>
      )}
    </div>
  );
}

function TestCaseCard({ testCase }: { testCase: TestCase }) {
  const sourceColors: Record<string, string> = {
    auto_failure: "bg-amber-100 text-amber-700",
    manual: "bg-blue-100 text-blue-700",
    auto_generated: "bg-purple-100 text-purple-700",
    proactive: "bg-indigo-100 text-indigo-700",
  };

  return (
    <Card className="bg-card/50">
      <CardContent className="p-4">
        <div className="flex items-start justify-between">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-2">
              <p className="font-mono text-[13px] font-medium">
                {testCase.name}
              </p>
              <span
                className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                  sourceColors[testCase.source] || "bg-muted text-muted-foreground"
                }`}
              >
                {testCase.source.replace("_", " ")}
              </span>
              {testCase.chaos_profile && testCase.chaos_profile !== "none" && (
                <span className="flex items-center gap-1 rounded bg-orange-100 px-1.5 py-0.5 text-[10px] font-medium text-orange-700">
                  <Zap className="h-2.5 w-2.5" />
                  {testCase.chaos_profile}
                </span>
              )}
            </div>
            <p className="mt-1 text-[12px] text-muted-foreground">
              {testCase.description || "No description"}
            </p>
            <div className="mt-2 flex gap-4 text-[11px] text-muted-foreground">
              <span>{testCase.assertions_count} assertions</span>
              {testCase.source_trace_id && (
                testCase.source === "proactive" && testCase.source_trace_id.startsWith("proactive:") ? (
                  <Link
                    href={`/dashboard/proactive/${testCase.source_trace_id.replace("proactive:", "")}`}
                    className="text-primary hover:underline"
                  >
                    Source scenario
                  </Link>
                ) : (
                  <Link
                    href={`/dashboard/traces/${testCase.source_trace_id}`}
                    className="text-primary hover:underline"
                  >
                    Source trace
                  </Link>
                )
              )}
              <span>
                {new Date(testCase.created_at).toLocaleDateString()}
              </span>
            </div>
          </div>
        </div>
      </CardContent>
    </Card>
  );
}
