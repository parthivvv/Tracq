"use client";

import { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import {
  ArrowLeft,
  Copy,
  Check,
  ShieldCheck,
  Wrench,
  AlertTriangle,
  Info,
} from "lucide-react";
import { api } from "@/lib/api";
import { StatusBadge } from "@/components/status-badge";
import { StatCard } from "@/components/stat-card";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import type { Contract, ContractDiff } from "@/types/api";

export default function ContractDetailPage() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [contract, setContract] = useState<Contract | null>(null);
  const [diff, setDiff] = useState<ContractDiff | null>(null);
  const [loading, setLoading] = useState(true);
  const [promoting, setPromoting] = useState(false);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!params.id) return;
    Promise.all([
      api.getContract(params.id),
      api.diffContract(params.id).catch(() => null),
    ])
      .then(([c, d]) => {
        setContract(c);
        setDiff(d);
      })
      .finally(() => setLoading(false));
  }, [params.id]);

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="h-12 animate-pulse rounded-xl bg-card/50" />
        <div className="h-64 animate-pulse rounded-xl bg-card/50" />
      </div>
    );
  }

  if (!contract) {
    return <p className="text-[13px] text-muted-foreground">Contract not found.</p>;
  }

  const parsed = contract.parsed as Record<string, unknown>;
  const tools = (parsed.tools as Array<Record<string, unknown>>) || [];
  const slos = (parsed.slos as Record<string, Record<string, unknown>>) || {};
  const budget = (parsed.budget as Record<string, number>) || {};
  const routing = (parsed.routing as Record<string, unknown>) || {};
  const llm = (parsed.llm as Record<string, unknown>) || {};

  async function handlePromote() {
    if (!contract) return;
    setPromoting(true);
    try {
      const updated = await api.promoteContract(contract.id);
      setContract(updated);
    } finally {
      setPromoting(false);
    }
  }

  function handleCopyYaml() {
    navigator.clipboard.writeText(contract?.yaml_content || "");
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }

  const severityIcon = (severity: string) => {
    if (severity === "critical")
      return <AlertTriangle className="h-3 w-3 text-red-500" />;
    if (severity === "warning")
      return <AlertTriangle className="h-3 w-3 text-amber-500" />;
    return <Info className="h-3 w-3 text-blue-500" />;
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => router.push("/dashboard/contracts")}
            className="h-7 px-2"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
          </Button>
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-[15px] font-semibold">
                Contract v{contract.version}
              </h2>
              <StatusBadge status={contract.status} />
            </div>
            <p className="text-[12px] text-muted-foreground">
              {contract.change_summary || "No changes"} · Inferred from{" "}
              {contract.inferred_from_traces} traces ·{" "}
              {new Date(contract.created_at).toLocaleDateString()}
            </p>
          </div>
        </div>

        <div className="flex gap-2">
          {contract.status === "draft" && (
            <Button
              size="sm"
              onClick={handlePromote}
              disabled={promoting}
              className="h-8 text-[12px]"
            >
              <ShieldCheck className="mr-1.5 h-3.5 w-3.5" />
              {promoting ? "Promoting..." : "Promote"}
            </Button>
          )}
        </div>
      </div>

      {/* Stats */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        <StatCard label="Tools" value={tools.length} />
        <StatCard
          label="Budget"
          value={budget.max_cost_per_trace_usd ? `$${budget.max_cost_per_trace_usd}` : "—"}
          detail="per trace"
        />
        <StatCard
          label="Success SLO"
          value={
            slos.success_rate
              ? `${((slos.success_rate.target as number) * 100).toFixed(1)}%`
              : "—"
          }
        />
        <StatCard
          label="Max steps"
          value={routing.max_steps != null ? String(routing.max_steps) : "—"}
        />
        <StatCard
          label="LLM calls"
          value={llm.max_calls_per_trace != null ? `max ${llm.max_calls_per_trace}` : "—"}
        />
      </div>

      {/* Diff */}
      {diff && diff.diffs && diff.diffs.length > 0 && (
        <Card className="border-amber-200/50 bg-amber-50/30">
          <CardHeader className="pb-2 pt-3 px-4">
            <CardTitle className="text-[12px] font-medium">
              Changes from v{diff.old_version} → v{diff.new_version}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2 px-4 pb-4 pt-0">
            {diff.diffs.map((d, i) => (
              <div
                key={i}
                className="flex items-start gap-2 rounded-lg bg-background/60 px-3 py-2"
              >
                {severityIcon(d.severity)}
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-[11px] text-muted-foreground">
                      {d.path}
                    </span>
                    <span className="text-[11px] font-medium">
                      {d.change}
                    </span>
                  </div>
                  <p className="mt-0.5 text-[12px] text-muted-foreground">
                    {d.detail}
                  </p>
                </div>
              </div>
            ))}
          </CardContent>
        </Card>
      )}

      <Tabs defaultValue="tools" className="space-y-3">
        <TabsList className="h-8">
          <TabsTrigger value="tools" className="text-[12px]">
            Tools ({tools.length})
          </TabsTrigger>
          <TabsTrigger value="yaml" className="text-[12px]">
            YAML
          </TabsTrigger>
          <TabsTrigger value="raw" className="text-[12px]">
            JSON
          </TabsTrigger>
        </TabsList>

        <TabsContent value="tools" className="space-y-2">
          {tools.length === 0 ? (
            <p className="py-8 text-center text-[13px] text-muted-foreground">
              No tools declared in this contract.
            </p>
          ) : (
            tools.map((tool, i) => (
              <Card key={i} className="bg-card/50">
                <CardContent className="p-4">
                  <div className="flex items-center gap-3">
                    <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-muted">
                      <Wrench className="h-3.5 w-3.5 text-muted-foreground" />
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="font-mono text-[13px] font-medium">
                        {tool.name as string}
                      </p>
                      <div className="mt-1 flex flex-wrap gap-2">
                        {((tool.permissions as string[]) || []).map((p) => (
                          <span
                            key={p}
                            className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                              p === "write" || p === "delete"
                                ? "bg-red-100 text-red-700"
                                : "bg-muted text-muted-foreground"
                            }`}
                          >
                            {p}
                          </span>
                        ))}
                        {tool.timeout_ms ? (
                          <span className="text-[11px] text-muted-foreground">
                            {tool.timeout_ms as number}ms timeout
                          </span>
                        ) : null}
                        {tool.rate_limit ? (
                          <span className="text-[11px] text-muted-foreground">
                            {tool.rate_limit as string}
                          </span>
                        ) : null}
                        {tool.requires_approval ? (
                          <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-medium text-amber-700">
                            requires approval
                          </span>
                        ) : null}
                      </div>
                    </div>
                  </div>
                </CardContent>
              </Card>
            ))
          )}
        </TabsContent>

        <TabsContent value="yaml">
          <Card className="bg-card/50">
            <CardHeader className="flex flex-row items-center justify-between pb-2 pt-3 px-4">
              <CardTitle className="text-[12px] font-medium uppercase tracking-wider text-muted-foreground">
                agent.yaml
              </CardTitle>
              <Button
                variant="ghost"
                size="sm"
                className="h-7"
                onClick={handleCopyYaml}
              >
                {copied ? (
                  <Check className="h-3 w-3 text-emerald-500" />
                ) : (
                  <Copy className="h-3 w-3" />
                )}
              </Button>
            </CardHeader>
            <CardContent className="px-4 pb-4 pt-0">
              <pre className="max-h-[500px] overflow-auto rounded-lg bg-muted/50 p-4 font-mono text-[11px] leading-relaxed">
                {contract.yaml_content}
              </pre>
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="raw">
          <Card className="bg-card/50">
            <CardContent className="p-4">
              <pre className="max-h-[500px] overflow-auto rounded-lg bg-muted/50 p-4 font-mono text-[11px] leading-relaxed">
                {JSON.stringify(parsed, null, 2)}
              </pre>
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  );
}
