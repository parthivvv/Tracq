"use client";

import { useEffect, useState } from "react";
import { Bot, FileText, FlaskConical } from "lucide-react";
import Link from "next/link";
import { api } from "@/lib/api";
import { StatusBadge } from "@/components/status-badge";
import { EmptyState } from "@/components/empty-state";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import type { Agent } from "@/types/api";

export default function AgentsPage() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [loading, setLoading] = useState(true);
  const [inferring, setInferring] = useState<string | null>(null);

  useEffect(() => {
    api
      .listAgents()
      .then((r) => setAgents(r.items))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  async function handleInfer(agentId: string) {
    setInferring(agentId);
    try {
      await api.inferContract(agentId);
    } finally {
      setInferring(null);
    }
  }

  if (loading) {
    return (
      <div className="space-y-3">
        {Array.from({ length: 2 }).map((_, i) => (
          <div key={i} className="h-20 animate-pulse rounded-lg bg-card/50" />
        ))}
      </div>
    );
  }

  if (agents.length === 0) {
    return (
      <EmptyState
        icon={Bot}
        title="No agents registered"
        description="Agents are auto-registered when you ingest traces. Send your first trace to get started."
      />
    );
  }

  return (
    <div className="space-y-4">
      <p className="text-xs text-muted-foreground">
        {agents.length} agent{agents.length !== 1 && "s"}
      </p>

      <div className="space-y-3">
        {agents.map((agent) => (
          <Card key={agent.id} className="bg-card/50">
            <CardContent className="p-4">
              <div className="flex items-start justify-between">
                <div>
                  <div className="flex items-center gap-2">
                    <Bot className="h-4 w-4 text-muted-foreground" />
                    <span className="text-sm font-medium">{agent.name}</span>
                    <StatusBadge status={agent.status} />
                  </div>
                  <p className="mt-1 text-[11px] text-muted-foreground">
                    {agent.description || "No description"}
                  </p>
                  <p className="mt-0.5 font-mono text-[10px] text-muted-foreground/60">
                    {agent.id}
                  </p>
                </div>
                <div className="flex gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    className="h-7 text-xs"
                    disabled={inferring === agent.id}
                    onClick={() => handleInfer(agent.id)}
                  >
                    <FileText className="mr-1.5 h-3 w-3" />
                    {inferring === agent.id
                      ? "Inferring..."
                      : "Infer Contract"}
                  </Button>
                  <Link href={`/dashboard/traces?agent_id=${agent.id}`}>
                    <Button
                      variant="ghost"
                      size="sm"
                      className="h-7 text-xs"
                    >
                      View Traces
                    </Button>
                  </Link>
                </div>
              </div>
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}
