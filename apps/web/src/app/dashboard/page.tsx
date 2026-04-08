"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Bot,
  CheckCircle2,
  FlaskConical,
  Radio,
  Sparkles,
  XCircle,
  Zap,
} from "lucide-react";
import { api } from "@/lib/api";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { DashboardOverview, DashboardItem, LiveEvent } from "@/types/api";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

const SEVERITY_COLORS: Record<string, string> = {
  error: "border-red-200 bg-red-50/50",
  warning: "border-amber-200 bg-amber-50/50",
  info: "",
};

const SEVERITY_ICONS: Record<string, typeof AlertTriangle> = {
  error: XCircle,
  warning: AlertTriangle,
  info: Activity,
};

export default function DashboardPage() {
  const [overview, setOverview] = useState<DashboardOverview | null>(null);
  const [liveEvents, setLiveEvents] = useState<LiveEvent[]>([]);
  const [connected, setConnected] = useState(false);
  const [loading, setLoading] = useState(true);
  const snapshotEpochRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const reconnectRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Fetch dashboard snapshot
  const fetchSnapshot = useCallback(async () => {
    const epoch = ++snapshotEpochRef.current;
    try {
      const data = await api.getDashboardOverview();
      if (snapshotEpochRef.current !== epoch) return;
      setOverview(data);
    } catch {
      // Snapshot fetch failed — keep existing data
    }
  }, []);

  // SSE connection using authenticated fetch streaming
  const connectSSE = useCallback(() => {
    const token = typeof window !== "undefined" ? localStorage.getItem("token") : null;
    if (!token) return;

    const controller = new AbortController();
    abortRef.current = controller;

    (async () => {
      try {
        const res = await fetch(`${API_BASE}/api/v1/events/stream`, {
          headers: { Authorization: `Bearer ${token}` },
          signal: controller.signal,
          cache: "no-store",
        });

        if (!res.ok || !res.body) {
          setConnected(false);
          reconnectRef.current = setTimeout(connectSSE, 5000);
          return;
        }

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        setConnected(true);

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;

          buffer += decoder.decode(value, { stream: true });

          // Parse SSE frames
          const parts = buffer.split("\n\n");
          buffer = parts.pop() || "";

          for (const part of parts) {
            const lines = part.split("\n");
            let eventType = "";
            let eventData = "";

            for (const line of lines) {
              if (line.startsWith("event: ")) eventType = line.slice(7);
              else if (line.startsWith("data: ")) eventData = line.slice(6);
            }

            if (eventType === "ping" || eventType === "connected") continue;
            if (!eventData) continue;

            try {
              const parsed = JSON.parse(eventData) as LiveEvent;
              setLiveEvents((prev) => [parsed, ...prev].slice(0, 30));

              // Debounced snapshot refetch on meaningful events
              if (debounceRef.current) clearTimeout(debounceRef.current);
              debounceRef.current = setTimeout(fetchSnapshot, 2000);
            } catch {
              // Ignore parse errors
            }
          }
        }
      } catch (e) {
        if ((e as Error).name === "AbortError") return;
        setConnected(false);
      }

      // Reconnect after disconnection
      if (!controller.signal.aborted) {
        setConnected(false);
        reconnectRef.current = setTimeout(connectSSE, 5000);
        fetchSnapshot();
      }
    })();
  }, [fetchSnapshot]);

  useEffect(() => {
    fetchSnapshot().finally(() => setLoading(false));
    connectSSE();

    return () => {
      abortRef.current?.abort();
      if (debounceRef.current) clearTimeout(debounceRef.current);
      if (reconnectRef.current) clearTimeout(reconnectRef.current);
    };
  }, [fetchSnapshot, connectSSE]);

  if (loading) {
    return (
      <div className="space-y-6">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <div key={i} className="h-24 animate-pulse rounded-xl bg-card/50" />
          ))}
        </div>
        <div className="h-64 animate-pulse rounded-xl bg-card/50" />
      </div>
    );
  }

  const s = overview?.summary;
  const hasData = s && (s.active_agents > 0 || s.traces_24h > 0);

  return (
    <div className="space-y-6">
      {/* Welcome for new users */}
      {!hasData && (
        <Card className="border-primary/20 bg-primary/[0.02]">
          <CardContent className="flex items-center justify-between p-5">
            <div>
              <p className="text-[14px] font-semibold">Welcome to Tracq</p>
              <p className="mt-1 text-[13px] text-muted-foreground">
                Connect your first agent to start capturing traces and generating proactive scenarios.
              </p>
            </div>
            <Link href="/dashboard/setup">
              <Button size="sm">
                Get started <ArrowRight className="ml-2 h-3.5 w-3.5" />
              </Button>
            </Link>
          </CardContent>
        </Card>
      )}

      {/* Connection indicator + summary stats */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <div className={`h-2 w-2 rounded-full ${connected ? "bg-emerald-500" : "bg-slate-300"}`} />
          <span className="text-[11px] text-muted-foreground">
            {connected ? "Live" : "Connecting..."}
          </span>
        </div>
      </div>

      {s && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <MiniStat label="Agents" value={s.active_agents} />
          <MiniStat label="Traces (24h)" value={s.traces_24h} />
          <MiniStat label="Running" value={s.running_runs} highlight={s.running_runs > 0 ? "blue" : undefined} />
          <MiniStat label="Failed (24h)" value={s.failed_runs_24h} highlight={s.failed_runs_24h > 0 ? "red" : undefined} />
          <MiniStat label="Open issues" value={s.open_issues} highlight={s.open_issues > 0 ? "amber" : undefined} />
          <MiniStat label="Warns (24h)" value={s.recent_warns_24h} highlight={s.recent_warns_24h > 0 ? "amber" : undefined} />
        </div>
      )}

      {/* Attention items */}
      {overview && overview.attention_items.length > 0 && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-[14px]">
              <AlertTriangle className="h-4 w-4 text-amber-500" />
              Needs attention
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 pt-0">
            {overview.attention_items.map((item, i) => (
              <AttentionRow key={`${item.entity_id}-${i}`} item={item} />
            ))}
          </CardContent>
        </Card>
      )}

      {/* Live feed + Activity feed side by side */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Live events (from SSE) */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-[14px]">
              <Radio className="h-4 w-4 text-emerald-500" />
              Live feed
            </CardTitle>
          </CardHeader>
          <CardContent className="pt-0">
            {liveEvents.length === 0 ? (
              <p className="text-[12px] text-muted-foreground">
                Waiting for live activity...
              </p>
            ) : (
              <div className="max-h-80 space-y-1.5 overflow-y-auto">
                {liveEvents.map((e) => (
                  <FeedRow key={e.id} item={{
                    type: e.type,
                    entity_kind: e.entity_kind,
                    entity_id: e.entity_id,
                    status: e.status,
                    severity: e.severity,
                    title: e.title,
                    summary: e.summary,
                    link: _eventLink(e),
                    occurred_at: new Date(e.occurred_at * 1000).toISOString(),
                  }} />
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        {/* Recent activity (from snapshot) */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-[14px]">Recent activity</CardTitle>
          </CardHeader>
          <CardContent className="pt-0">
            {overview && overview.activity_feed.length > 0 ? (
              <div className="max-h-80 space-y-1.5 overflow-y-auto">
                {overview.activity_feed.map((item, i) => (
                  <FeedRow key={`${item.entity_id}-${i}`} item={item} />
                ))}
              </div>
            ) : (
              <p className="text-[12px] text-muted-foreground">
                No recent activity.
              </p>
            )}
          </CardContent>
        </Card>
      </div>

      {/* Health + Quick actions */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {/* Service health */}
        {overview?.health && (
          <Card>
            <CardHeader className="pb-3">
              <CardTitle className="text-[14px]">Service health</CardTitle>
            </CardHeader>
            <CardContent className="pt-0">
              <div className="flex flex-wrap gap-3">
                {Object.entries(overview.health).map(([name, status]) => (
                  <div key={name} className="flex items-center gap-2 rounded-lg bg-muted/40 px-3 py-2">
                    <div className={`h-2 w-2 rounded-full ${
                      status === "ok" ? "bg-emerald-500" : status === "degraded" ? "bg-amber-500" : "bg-red-500"
                    }`} />
                    <span className="text-[12px] font-medium capitalize">{name}</span>
                  </div>
                ))}
              </div>
            </CardContent>
          </Card>
        )}

        {/* Quick actions */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-[14px]">Quick actions</CardTitle>
          </CardHeader>
          <CardContent className="pt-0">
            <div className="flex flex-wrap gap-2">
              <Link href="/dashboard/traces">
                <Button variant="outline" size="sm" className="h-7 text-[11px]">
                  <Activity className="mr-1.5 h-3 w-3" /> Traces
                </Button>
              </Link>
              <Link href="/dashboard/proactive">
                <Button variant="outline" size="sm" className="h-7 text-[11px]">
                  <Sparkles className="mr-1.5 h-3 w-3" /> Proactive
                </Button>
              </Link>
              <Link href="/dashboard/tests">
                <Button variant="outline" size="sm" className="h-7 text-[11px]">
                  <FlaskConical className="mr-1.5 h-3 w-3" /> Tests
                </Button>
              </Link>
              <Link href="/dashboard/agents">
                <Button variant="outline" size="sm" className="h-7 text-[11px]">
                  <Bot className="mr-1.5 h-3 w-3" /> Agents
                </Button>
              </Link>
            </div>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function MiniStat({
  label,
  value,
  highlight,
}: {
  label: string;
  value: number;
  highlight?: "red" | "amber" | "blue";
}) {
  const highlightClass = highlight === "red"
    ? "text-red-600"
    : highlight === "amber"
      ? "text-amber-600"
      : highlight === "blue"
        ? "text-blue-600"
        : "";

  return (
    <div className="rounded-lg border bg-card/50 px-3 py-2.5">
      <p className="text-[10px] font-medium uppercase tracking-wider text-muted-foreground">
        {label}
      </p>
      <p className={`mt-0.5 text-[18px] font-semibold tabular-nums leading-none ${highlightClass}`}>
        {value}
      </p>
    </div>
  );
}

function AttentionRow({ item }: { item: DashboardItem }) {
  const Icon = SEVERITY_ICONS[item.severity || "info"] || Activity;
  const borderClass = SEVERITY_COLORS[item.severity || "info"] || "";

  return (
    <div className={`flex items-center gap-3 rounded-lg border px-3 py-2 ${borderClass}`}>
      <Icon className={`h-4 w-4 shrink-0 ${
        item.severity === "error" ? "text-red-500" : "text-amber-500"
      }`} />
      <div className="min-w-0 flex-1">
        <p className="truncate text-[12px] font-medium">{item.title}</p>
        <p className="truncate text-[11px] text-muted-foreground">{item.summary}</p>
      </div>
      {item.link && (
        <Link href={item.link}>
          <Button variant="ghost" size="sm" className="h-6 px-2 text-[10px]">
            View <ArrowRight className="ml-1 h-2.5 w-2.5" />
          </Button>
        </Link>
      )}
    </div>
  );
}

function FeedRow({ item }: { item: DashboardItem }) {
  const time = item.occurred_at
    ? new Date(item.occurred_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })
    : "";

  return (
    <div className="flex items-center gap-3 rounded-lg px-2 py-1.5 hover:bg-muted/30">
      <div className={`h-1.5 w-1.5 shrink-0 rounded-full ${
        item.status === "failed" || item.status === "error" ? "bg-red-500" :
        item.status === "passed" ? "bg-emerald-500" :
        item.status === "running" || item.status === "pending" ? "bg-blue-500" :
        "bg-slate-400"
      }`} />
      <div className="min-w-0 flex-1">
        {item.link ? (
          <Link href={item.link} className="truncate text-[12px] font-medium hover:underline">
            {item.title}
          </Link>
        ) : (
          <p className="truncate text-[12px] font-medium">{item.title}</p>
        )}
        <p className="truncate text-[11px] text-muted-foreground">{item.summary}</p>
      </div>
      <span className="shrink-0 text-[10px] tabular-nums text-muted-foreground">
        {time}
      </span>
    </div>
  );
}

function _eventLink(e: LiveEvent): string | undefined {
  if (e.entity_kind === "trace" && e.trace_id) return `/dashboard/traces/${e.trace_id}`;
  if (e.entity_kind === "test_run" && e.entity_id) return `/dashboard/tests/runs/${e.entity_id}`;
  if (e.entity_kind === "proactive_scenario" && e.scenario_id) return `/dashboard/proactive/${e.scenario_id}`;
  if (e.entity_kind === "proactive_batch") return "/dashboard/proactive";
  // gate_decision and issue detail pages do not exist yet — no link
  return undefined;
}
