"use client";

import { useEffect, useState } from "react";
import {
  Loader2,
  MessageSquare,
  Play,
  Plus,
  CheckCircle2,
  XCircle,
  User,
  Bot,
} from "lucide-react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { StatusBadge } from "@/components/status-badge";
import { EmptyState } from "@/components/empty-state";
import type { Agent } from "@/types/api";

interface ConversationScenario {
  id: string;
  agent_id: string;
  name: string;
  description: string;
  persona_name: string;
  persona_description: string;
  first_user_message: string;
  max_turns: number;
  success_criteria: Record<string, unknown>[];
  created_at: string;
}

interface ConversationRun {
  id: string;
  scenario_id: string;
  status: string;
  turns: ConversationTurn[];
  verdict: string;
  verdict_reasoning: string;
  total_cost_usd: number;
  duration_ms: number;
  created_at: string;
}

interface ConversationTurn {
  role: "user" | "assistant";
  content: string;
  tool_calls?: { name: string; input: Record<string, unknown> }[];
  cost_usd?: number;
}

export default function ConversationsPage() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [selectedAgentId, setSelectedAgentId] = useState("");
  const [scenarios, setScenarios] = useState<ConversationScenario[]>([]);
  const [loading, setLoading] = useState(true);
  const [generating, setGenerating] = useState(false);
  const [runningId, setRunningId] = useState<string | null>(null);
  const [activeRun, setActiveRun] = useState<ConversationRun | null>(null);

  useEffect(() => {
    api
      .listAgents()
      .then((r) => {
        setAgents(r.items);
        if (r.items.length > 0) setSelectedAgentId(r.items[0].id);
      })
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (!selectedAgentId) return;
    api
      .listConversationScenarios(selectedAgentId)
      .then((r) => setScenarios(r.items as unknown as ConversationScenario[]))
      .catch(() => setScenarios([]));
  }, [selectedAgentId]);

  async function handleGenerate() {
    if (!selectedAgentId) return;
    setGenerating(true);
    try {
      const result = await api.generateConversationScenarios(selectedAgentId);
      const newScenarios = (result as { scenarios?: ConversationScenario[] })
        .scenarios;
      if (newScenarios) {
        setScenarios((prev) => [...prev, ...newScenarios]);
      }
      // Refresh list
      const r = await api.listConversationScenarios(selectedAgentId);
      setScenarios(r.items as unknown as ConversationScenario[]);
    } catch {
      // ignore
    } finally {
      setGenerating(false);
    }
  }

  async function handleRun(scenarioId: string) {
    setRunningId(scenarioId);
    setActiveRun(null);
    try {
      const result = await api.runConversation(scenarioId);
      setActiveRun(result as unknown as ConversationRun);
    } catch {
      // ignore
    } finally {
      setRunningId(null);
    }
  }

  if (loading) {
    return (
      <div className="space-y-4">
        {[1, 2, 3].map((i) => (
          <div key={i} className="h-24 animate-pulse rounded-xl bg-card/50" />
        ))}
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Agent selector + generate */}
      <div className="flex items-center gap-4">
        <label className="text-[13px] font-medium text-muted-foreground">
          Agent
        </label>
        <select
          value={selectedAgentId}
          onChange={(e) => setSelectedAgentId(e.target.value)}
          className="h-9 rounded-lg border border-input bg-background px-3 text-[13px] outline-none focus:ring-2 focus:ring-ring"
        >
          {agents.map((a) => (
            <option key={a.id} value={a.id}>
              {a.name}
            </option>
          ))}
        </select>
        <Button
          size="sm"
          variant="outline"
          onClick={handleGenerate}
          disabled={generating || !selectedAgentId}
          className="h-8 text-[12px]"
        >
          {generating ? (
            <>
              <Loader2 className="mr-1.5 h-3 w-3 animate-spin" />
              Generating...
            </>
          ) : (
            <>
              <Plus className="mr-1.5 h-3 w-3" />
              Generate scenarios
            </>
          )}
        </Button>
      </div>

      {scenarios.length === 0 ? (
        <EmptyState
          icon={MessageSquare}
          title="No conversation scenarios"
          description='Click "Generate scenarios" to create multi-turn test conversations with AI-generated personas tailored to this agent.'
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {/* Scenarios list */}
          <div className="space-y-3">
            <p className="text-[12px] text-muted-foreground">
              {scenarios.length} scenario{scenarios.length !== 1 && "s"}
            </p>
            {scenarios.map((s) => (
              <Card key={s.id} className="bg-card/50">
                <CardContent className="p-4">
                  <div className="flex items-start justify-between">
                    <div className="min-w-0 flex-1">
                      <p className="text-[13px] font-medium">{s.name}</p>
                      <p className="mt-0.5 text-[12px] text-muted-foreground">
                        {s.description}
                      </p>
                      <div className="mt-2 flex items-center gap-3 text-[11px] text-muted-foreground">
                        <span className="flex items-center gap-1">
                          <User className="h-3 w-3" />
                          {s.persona_name}
                        </span>
                        <span>Max {s.max_turns} turns</span>
                        <span>{s.success_criteria?.length || 0} criteria</span>
                      </div>
                      <p className="mt-1.5 rounded bg-muted/50 px-2 py-1 text-[11px] italic text-muted-foreground">
                        &ldquo;{s.first_user_message}&rdquo;
                      </p>
                    </div>
                    <Button
                      size="sm"
                      className="ml-3 h-7 shrink-0 text-[11px]"
                      disabled={runningId === s.id}
                      onClick={() => handleRun(s.id)}
                    >
                      {runningId === s.id ? (
                        <Loader2 className="h-3 w-3 animate-spin" />
                      ) : (
                        <>
                          <Play className="mr-1 h-3 w-3" />
                          Run
                        </>
                      )}
                    </Button>
                  </div>
                </CardContent>
              </Card>
            ))}
          </div>

          {/* Run results */}
          <div>
            {!activeRun && !runningId && (
              <EmptyState
                icon={MessageSquare}
                title="No results yet"
                description="Select a scenario and click Run to see the multi-turn conversation results."
              />
            )}

            {runningId && !activeRun && (
              <Card>
                <CardContent className="flex items-center justify-center p-12">
                  <div className="text-center">
                    <Loader2 className="mx-auto h-8 w-8 animate-spin text-muted-foreground" />
                    <p className="mt-4 text-[13px] text-muted-foreground">
                      Running conversation with real LLM calls...
                    </p>
                  </div>
                </CardContent>
              </Card>
            )}

            {activeRun && <ConversationRunView run={activeRun} />}
          </div>
        </div>
      )}
    </div>
  );
}

function ConversationRunView({ run }: { run: ConversationRun }) {
  const passed = run.verdict === "pass" || run.verdict === "passed";

  return (
    <div className="space-y-4">
      {/* Verdict */}
      <Card
        className={
          passed
            ? "border-emerald-200 bg-emerald-50/50"
            : "border-red-200 bg-red-50/50"
        }
      >
        <CardContent className="p-4">
          <div className="flex items-center gap-2">
            {passed ? (
              <CheckCircle2 className="h-4 w-4 text-emerald-500" />
            ) : (
              <XCircle className="h-4 w-4 text-red-500" />
            )}
            <span className="text-[14px] font-medium">
              {passed ? "Conversation passed" : "Conversation failed"}
            </span>
          </div>
          {run.verdict_reasoning && (
            <p className="mt-1.5 text-[12px] text-muted-foreground">
              {run.verdict_reasoning}
            </p>
          )}
          <div className="mt-2 flex gap-4 text-[11px] text-muted-foreground">
            <span>{run.turns?.length || 0} turns</span>
            <span>${(run.total_cost_usd || 0).toFixed(4)}</span>
            <span>{((run.duration_ms || 0) / 1000).toFixed(1)}s</span>
          </div>
        </CardContent>
      </Card>

      {/* Conversation */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-[14px]">Conversation</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 pt-0">
          {(run.turns || []).map((turn, i) => (
            <div
              key={i}
              className={`flex gap-3 ${
                turn.role === "user" ? "" : ""
              }`}
            >
              <div
                className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${
                  turn.role === "user"
                    ? "bg-muted"
                    : "bg-foreground/10"
                }`}
              >
                {turn.role === "user" ? (
                  <User className="h-3.5 w-3.5 text-muted-foreground" />
                ) : (
                  <Bot className="h-3.5 w-3.5" />
                )}
              </div>
              <div className="min-w-0 flex-1">
                <p className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
                  {turn.role === "user" ? "User" : "Agent"}
                </p>
                <p className="mt-0.5 text-[13px] leading-relaxed">
                  {turn.content}
                </p>
                {turn.tool_calls && turn.tool_calls.length > 0 && (
                  <div className="mt-1.5 space-y-1">
                    {turn.tool_calls.map((tc, j) => (
                      <div
                        key={j}
                        className="flex items-center gap-2 rounded bg-muted/50 px-2 py-1 font-mono text-[11px]"
                      >
                        <span className="font-medium">{tc.name}</span>
                        <span className="text-muted-foreground">
                          {JSON.stringify(tc.input).slice(0, 60)}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
