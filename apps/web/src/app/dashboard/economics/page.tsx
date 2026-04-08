"use client";

import { useEffect, useState } from "react";
import { DollarSign, TrendingDown, TrendingUp } from "lucide-react";
import { api } from "@/lib/api";
import { StatCard } from "@/components/stat-card";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { EmptyState } from "@/components/empty-state";
import type { Agent, Trace } from "@/types/api";

export default function EconomicsPage() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [traces, setTraces] = useState<Trace[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      api.listAgents().catch(() => ({ items: [] })),
      api.listTraces({ limit: 200 }).catch(() => ({ items: [] })),
    ]).then(([a, t]) => {
      setAgents(a.items);
      setTraces(t.items);
      setLoading(false);
    });
  }, []);

  if (loading) {
    return (
      <div className="space-y-4">
        {[1, 2, 3, 4].map((i) => (
          <div key={i} className="h-24 animate-pulse rounded-xl bg-card/50" />
        ))}
      </div>
    );
  }

  if (traces.length === 0) {
    return (
      <EmptyState
        icon={DollarSign}
        title="No cost data"
        description="Cost analytics appear once your agents start sending traces. Each trace tracks LLM and tool call costs."
      />
    );
  }

  // Aggregate costs
  const totalCost = traces.reduce((s, t) => s + t.total_cost_usd, 0);
  const avgCostPerTrace = totalCost / traces.length;
  const totalTokens = traces.reduce((s, t) => s + t.total_tokens, 0);
  const okTraces = traces.filter((t) => t.status === "ok");
  const costPerSuccess = okTraces.length > 0
    ? traces.reduce((s, t) => s + t.total_cost_usd, 0) / okTraces.length
    : 0;

  // Per-agent costs
  const agentCosts: Record<string, { cost: number; traces: number; tokens: number; name: string }> = {};
  for (const trace of traces) {
    if (!agentCosts[trace.agent_id]) {
      const agent = agents.find((a) => a.id === trace.agent_id);
      agentCosts[trace.agent_id] = {
        cost: 0,
        traces: 0,
        tokens: 0,
        name: agent?.name || trace.agent_id.slice(0, 8),
      };
    }
    agentCosts[trace.agent_id].cost += trace.total_cost_usd;
    agentCosts[trace.agent_id].traces += 1;
    agentCosts[trace.agent_id].tokens += trace.total_tokens;
  }

  const sortedAgents = Object.entries(agentCosts).sort(
    ([, a], [, b]) => b.cost - a.cost,
  );

  // Cost distribution by day
  const dailyCosts: Record<string, { cost: number; traces: number }> = {};
  for (const trace of traces) {
    const day = trace.started_at.split("T")[0];
    if (!dailyCosts[day]) dailyCosts[day] = { cost: 0, traces: 0 };
    dailyCosts[day].cost += trace.total_cost_usd;
    dailyCosts[day].traces += 1;
  }

  const sortedDays = Object.entries(dailyCosts).sort(
    ([a], [b]) => a.localeCompare(b),
  );

  // Most expensive traces
  const expensiveTraces = [...traces]
    .sort((a, b) => b.total_cost_usd - a.total_cost_usd)
    .slice(0, 5);

  return (
    <div className="space-y-8">
      {/* Summary stats */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label="Total spend"
          value={`$${totalCost.toFixed(2)}`}
          detail={`${traces.length} traces`}
        />
        <StatCard
          label="Avg cost / trace"
          value={`$${avgCostPerTrace.toFixed(4)}`}
          detail="Across all agents"
        />
        <StatCard
          label="Cost / success"
          value={`$${costPerSuccess.toFixed(4)}`}
          detail={`${okTraces.length} successful traces`}
        />
        <StatCard
          label="Total tokens"
          value={totalTokens.toLocaleString()}
          detail="LLM token usage"
        />
      </div>

      {/* Per-agent breakdown */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-[14px] font-semibold">
            Cost by agent
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-2 pt-0">
          {sortedAgents.map(([agentId, data]) => {
            const pct = totalCost > 0 ? (data.cost / totalCost) * 100 : 0;
            return (
              <div key={agentId} className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <span className="text-[13px] font-medium">{data.name}</span>
                    <span className="text-[12px] text-muted-foreground">
                      {data.traces} traces
                    </span>
                  </div>
                  <div className="flex items-center gap-3 text-[13px] tabular-nums">
                    <span className="text-muted-foreground">
                      ${(data.cost / data.traces).toFixed(4)}/trace
                    </span>
                    <span className="font-medium">${data.cost.toFixed(4)}</span>
                  </div>
                </div>
                <div className="h-2 rounded-full bg-muted">
                  <div
                    className="h-2 rounded-full bg-foreground/20"
                    style={{ width: `${Math.max(pct, 1)}%` }}
                  />
                </div>
              </div>
            );
          })}
        </CardContent>
      </Card>

      {/* Daily trend */}
      {sortedDays.length > 1 && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-[14px] font-semibold">
              Daily spend
            </CardTitle>
          </CardHeader>
          <CardContent className="pt-0">
            <div className="space-y-1">
              {sortedDays.map(([day, data]) => {
                const maxCost = Math.max(
                  ...sortedDays.map(([, d]) => d.cost),
                );
                const pct = maxCost > 0 ? (data.cost / maxCost) * 100 : 0;
                return (
                  <div key={day} className="flex items-center gap-3">
                    <span className="w-24 shrink-0 text-[12px] tabular-nums text-muted-foreground">
                      {day}
                    </span>
                    <div className="flex-1">
                      <div className="h-5 rounded bg-muted">
                        <div
                          className="flex h-5 items-center rounded bg-foreground/10 px-2"
                          style={{ width: `${Math.max(pct, 3)}%` }}
                        >
                          <span className="text-[10px] tabular-nums font-medium">
                            ${data.cost.toFixed(4)}
                          </span>
                        </div>
                      </div>
                    </div>
                    <span className="w-16 shrink-0 text-right text-[11px] text-muted-foreground">
                      {data.traces} traces
                    </span>
                  </div>
                );
              })}
            </div>
          </CardContent>
        </Card>
      )}

      {/* Most expensive traces */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-[14px] font-semibold">
            Most expensive traces
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-1.5 pt-0">
          {expensiveTraces.map((trace) => (
            <a
              key={trace.trace_id}
              href={`/dashboard/traces/${trace.trace_id}`}
              className="flex items-center justify-between rounded-lg bg-muted/40 px-3 py-2 transition-colors hover:bg-muted/60"
            >
              <div className="min-w-0 flex-1">
                <p className="truncate text-[13px] font-medium">
                  {trace.name || trace.trace_id.slice(0, 12)}
                </p>
                <p className="text-[11px] text-muted-foreground">
                  {trace.total_tokens.toLocaleString()} tokens ·{" "}
                  {trace.tool_call_count} tools · {trace.duration_ms}ms
                </p>
              </div>
              <span className="shrink-0 text-[14px] font-semibold tabular-nums">
                ${trace.total_cost_usd.toFixed(4)}
              </span>
            </a>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
