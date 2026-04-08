"use client";

import { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, Wrench, Brain, Clock, DollarSign } from "lucide-react";
import { api } from "@/lib/api";
import { StatusBadge } from "@/components/status-badge";
import { StatCard } from "@/components/stat-card";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { TraceDetail } from "@/types/api";

export default function TraceDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [trace, setTrace] = useState<TraceDetail | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!params.id) return;
    api
      .getTrace(params.id)
      .then(setTrace)
      .catch(() => {})
      .finally(() => setLoading(false));
  }, [params.id]);

  if (loading) {
    return <div className="h-64 animate-pulse rounded-lg bg-card/50" />;
  }

  if (!trace) {
    return <p className="text-sm text-muted-foreground">Trace not found.</p>;
  }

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
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-semibold">
              {trace.name || trace.trace_id}
            </h2>
            <StatusBadge status={trace.status} />
          </div>
          <p className="font-mono text-[11px] text-muted-foreground">
            {trace.trace_id}
          </p>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <StatCard label="Duration" value={`${trace.duration_ms}ms`} />
        <StatCard label="Cost" value={`$${trace.total_cost_usd.toFixed(4)}`} />
        <StatCard label="Tokens" value={trace.total_tokens.toLocaleString()} />
        <StatCard
          label="Steps"
          value={trace.tool_call_count + trace.llm_call_count}
          detail={`${trace.tool_call_count} tools, ${trace.llm_call_count} LLM`}
        />
      </div>

      {/* Input/Output preview */}
      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <Card className="bg-card/50">
          <CardHeader className="pb-2 pt-3 px-4">
            <CardTitle className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
              Input
            </CardTitle>
          </CardHeader>
          <CardContent className="px-4 pb-3">
            <p className="text-xs leading-relaxed">{trace.input_preview || "—"}</p>
          </CardContent>
        </Card>
        <Card className="bg-card/50">
          <CardHeader className="pb-2 pt-3 px-4">
            <CardTitle className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
              Output
            </CardTitle>
          </CardHeader>
          <CardContent className="px-4 pb-3">
            <p className="text-xs leading-relaxed">{trace.output_preview || "—"}</p>
          </CardContent>
        </Card>
      </div>

      <Tabs defaultValue="timeline" className="space-y-3">
        <TabsList className="h-8">
          <TabsTrigger value="timeline" className="text-xs">
            Timeline
          </TabsTrigger>
          <TabsTrigger value="tools" className="text-xs">
            Tool Calls ({trace.tool_calls.length})
          </TabsTrigger>
          <TabsTrigger value="llm" className="text-xs">
            LLM Calls ({trace.llm_calls.length})
          </TabsTrigger>
        </TabsList>

        <TabsContent value="timeline" className="space-y-1">
          {trace.tool_calls.map((tc, i) => (
            <div
              key={i}
              className="flex items-center gap-3 rounded-md border border-border/30 bg-card/30 px-3 py-2"
            >
              <Wrench className="h-3.5 w-3.5 shrink-0 text-blue-400" />
              <span className="min-w-0 flex-1 truncate font-mono text-xs">
                {tc.tool_name}
              </span>
              <StatusBadge
                status={tc.status_code < 400 ? "ok" : "error"}
                className="shrink-0"
              />
              <span className="shrink-0 text-[11px] tabular-nums text-muted-foreground">
                <Clock className="mr-1 inline h-3 w-3" />
                {tc.latency_ms}ms
              </span>
              {tc.cost_usd > 0 && (
                <span className="shrink-0 text-[11px] tabular-nums text-muted-foreground">
                  <DollarSign className="mr-0.5 inline h-3 w-3" />
                  {tc.cost_usd.toFixed(4)}
                </span>
              )}
            </div>
          ))}
          {trace.llm_calls.map((lc, i) => (
            <div
              key={`llm-${i}`}
              className="flex items-center gap-3 rounded-md border border-border/30 bg-card/30 px-3 py-2"
            >
              <Brain className="h-3.5 w-3.5 shrink-0 text-violet-400" />
              <span className="min-w-0 flex-1 truncate font-mono text-xs">
                {lc.model}
              </span>
              <span className="shrink-0 text-[11px] tabular-nums text-muted-foreground">
                {lc.total_tokens.toLocaleString()} tokens
              </span>
              <span className="shrink-0 text-[11px] tabular-nums text-muted-foreground">
                <Clock className="mr-1 inline h-3 w-3" />
                {lc.latency_ms}ms
              </span>
              <span className="shrink-0 text-[11px] tabular-nums text-muted-foreground">
                <DollarSign className="mr-0.5 inline h-3 w-3" />
                {lc.cost_usd.toFixed(4)}
              </span>
            </div>
          ))}
        </TabsContent>

        <TabsContent value="tools" className="space-y-2">
          {trace.tool_calls.map((tc, i) => (
            <Card key={i} className="bg-card/30">
              <CardContent className="p-3">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs font-medium">
                      {tc.tool_name}
                    </span>
                    <StatusBadge
                      status={tc.status_code < 400 ? "ok" : "error"}
                    />
                  </div>
                  <span className="text-[11px] text-muted-foreground">
                    {tc.latency_ms}ms
                  </span>
                </div>
                <div className="mt-2 grid grid-cols-2 gap-2">
                  <div>
                    <p className="mb-1 text-[10px] uppercase tracking-wider text-muted-foreground">
                      Input
                    </p>
                    <pre className="max-h-32 overflow-auto rounded bg-black/20 p-2 font-mono text-[11px] text-muted-foreground">
                      {formatJson(tc.input_data)}
                    </pre>
                  </div>
                  <div>
                    <p className="mb-1 text-[10px] uppercase tracking-wider text-muted-foreground">
                      Output
                    </p>
                    <pre className="max-h-32 overflow-auto rounded bg-black/20 p-2 font-mono text-[11px] text-muted-foreground">
                      {formatJson(tc.output_data)}
                    </pre>
                  </div>
                </div>
              </CardContent>
            </Card>
          ))}
        </TabsContent>

        <TabsContent value="llm" className="space-y-2">
          {trace.llm_calls.map((lc, i) => (
            <Card key={i} className="bg-card/30">
              <CardContent className="flex items-center justify-between p-3">
                <div>
                  <span className="font-mono text-xs font-medium">
                    {lc.model}
                  </span>
                  <span className="ml-2 text-[11px] text-muted-foreground">
                    {lc.provider}
                  </span>
                </div>
                <div className="flex gap-4 text-[11px] tabular-nums text-muted-foreground">
                  <span>{lc.prompt_tokens} in</span>
                  <span>{lc.completion_tokens} out</span>
                  <span>{lc.latency_ms}ms</span>
                  <span>${lc.cost_usd.toFixed(4)}</span>
                </div>
              </CardContent>
            </Card>
          ))}
        </TabsContent>
      </Tabs>
    </div>
  );
}

function formatJson(data: unknown): string {
  if (typeof data === "string") {
    try {
      return JSON.stringify(JSON.parse(data), null, 2);
    } catch {
      return data;
    }
  }
  return JSON.stringify(data, null, 2);
}
