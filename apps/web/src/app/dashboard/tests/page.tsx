"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  FlaskConical,
  Loader2,
  Play,
  CheckCircle2,
  XCircle,
} from "lucide-react";
import { api } from "@/lib/api";
import { EmptyState } from "@/components/empty-state";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import type { TestSuite, TestRun } from "@/types/api";

export default function TestsPage() {
  const [suites, setSuites] = useState<TestSuite[]>([]);
  const [loading, setLoading] = useState(true);
  const [runningId, setRunningId] = useState<string | null>(null);
  const [runResults, setRunResults] = useState<Record<string, TestRun>>({});

  useEffect(() => {
    api
      .listSuites()
      .then((r) => setSuites(r.items))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  async function handleRun(suiteId: string) {
    setRunningId(suiteId);
    try {
      const run = await api.runSuite(suiteId);
      // Poll for completion
      const poll = setInterval(async () => {
        try {
          const updated = await api.getRun(run.id);
          if (updated.status !== "pending" && updated.status !== "running") {
            clearInterval(poll);
            setRunResults((prev) => ({ ...prev, [suiteId]: updated }));
            setRunningId(null);
          }
        } catch {
          clearInterval(poll);
          setRunningId(null);
        }
      }, 3000);
    } catch {
      setRunningId(null);
    }
  }

  if (loading) {
    return (
      <div className="space-y-3">
        {[1, 2].map((i) => (
          <div key={i} className="h-20 animate-pulse rounded-xl bg-card/50" />
        ))}
      </div>
    );
  }

  if (suites.length === 0) {
    return (
      <EmptyState
        icon={FlaskConical}
        title="No test suites"
        description="Test suites are auto-generated from production failures. Send traces with the SDK, and Tracq will compile regression tests automatically."
      />
    );
  }

  return (
    <div className="space-y-4">
      <p className="text-[12px] text-muted-foreground">
        {suites.length} test suite{suites.length !== 1 && "s"}
      </p>

      <div className="space-y-3">
        {suites.map((suite) => {
          const lastRun = runResults[suite.id];
          return (
            <Card key={suite.id} className="bg-card/50">
              <CardContent className="p-4">
                <div className="flex items-center justify-between">
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <Link
                        href={`/dashboard/tests/${suite.id}`}
                        className="text-[13px] font-medium hover:underline"
                      >
                        {suite.name}
                      </Link>
                      {lastRun && (
                        <StatusBadge status={lastRun.status} />
                      )}
                    </div>
                    <p className="mt-0.5 text-[12px] text-muted-foreground">
                      {suite.description || "No description"} · Agent{" "}
                      {suite.agent_id.slice(0, 8)}
                      {suite.cases?.length !== undefined &&
                        ` · ${suite.cases.length} cases`}
                    </p>
                    {lastRun && (
                      <div className="mt-1.5 flex items-center gap-3 text-[11px]">
                        <span className="flex items-center gap-1 text-emerald-600">
                          <CheckCircle2 className="h-3 w-3" />
                          {lastRun.passed}
                        </span>
                        <span className="flex items-center gap-1 text-red-500">
                          <XCircle className="h-3 w-3" />
                          {lastRun.failed}
                        </span>
                        <span className="text-muted-foreground">
                          {(lastRun.duration_ms / 1000).toFixed(1)}s
                        </span>
                        <Link
                          href={`/dashboard/tests/runs/${lastRun.id}`}
                          className="flex items-center gap-0.5 text-primary hover:underline"
                        >
                          Details <ArrowRight className="h-2.5 w-2.5" />
                        </Link>
                      </div>
                    )}
                  </div>
                  <div className="flex items-center gap-2">
                    <Link href={`/dashboard/tests/${suite.id}`}>
                      <Button variant="outline" size="sm" className="h-7 text-[12px]">
                        View
                      </Button>
                    </Link>
                    <Button
                      size="sm"
                      className="h-7 text-[12px]"
                      disabled={runningId === suite.id}
                      onClick={() => handleRun(suite.id)}
                    >
                      {runningId === suite.id ? (
                        <>
                          <Loader2 className="mr-1.5 h-3 w-3 animate-spin" />
                          Running...
                        </>
                      ) : (
                        <>
                          <Play className="mr-1.5 h-3 w-3" />
                          Run
                        </>
                      )}
                    </Button>
                  </div>
                </div>
              </CardContent>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
