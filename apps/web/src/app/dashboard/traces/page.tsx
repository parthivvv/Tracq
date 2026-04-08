"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Activity } from "lucide-react";
import { api } from "@/lib/api";
import { StatusBadge } from "@/components/status-badge";
import { EmptyState } from "@/components/empty-state";
import type { Trace } from "@/types/api";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

export default function TracesPage() {
  const [traces, setTraces] = useState<Trace[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api
      .listTraces({ limit: 100 })
      .then((r) => setTraces(r.items))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return <TracesLoading />;
  }

  if (traces.length === 0) {
    return (
      <EmptyState
        icon={Activity}
        title="No traces yet"
        description="Traces will appear here once your agents start sending data via the SDK or API."
      />
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <p className="text-xs text-muted-foreground">
          {traces.length} traces
        </p>
      </div>

      <div className="rounded-lg border border-border/50">
        <Table>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead className="w-16 text-[11px]">Status</TableHead>
              <TableHead className="text-[11px]">Name</TableHead>
              <TableHead className="text-[11px]">Tools</TableHead>
              <TableHead className="text-[11px]">LLM</TableHead>
              <TableHead className="text-right text-[11px]">Duration</TableHead>
              <TableHead className="text-right text-[11px]">Cost</TableHead>
              <TableHead className="text-right text-[11px]">Tokens</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {traces.map((trace) => (
              <TableRow key={trace.trace_id} className="group">
                <TableCell>
                  <StatusBadge status={trace.status} />
                </TableCell>
                <TableCell>
                  <Link
                    href={`/dashboard/traces/${trace.trace_id}`}
                    className="text-xs font-medium text-foreground group-hover:text-primary"
                  >
                    {trace.name || trace.trace_id}
                  </Link>
                  <p className="mt-0.5 truncate text-[11px] text-muted-foreground">
                    {trace.input_preview.slice(0, 80)}
                  </p>
                </TableCell>
                <TableCell className="text-xs tabular-nums text-muted-foreground">
                  {trace.tool_call_count}
                </TableCell>
                <TableCell className="text-xs tabular-nums text-muted-foreground">
                  {trace.llm_call_count}
                </TableCell>
                <TableCell className="text-right text-xs tabular-nums text-muted-foreground">
                  {trace.duration_ms.toLocaleString()}ms
                </TableCell>
                <TableCell className="text-right text-xs tabular-nums text-muted-foreground">
                  ${trace.total_cost_usd.toFixed(4)}
                </TableCell>
                <TableCell className="text-right text-xs tabular-nums text-muted-foreground">
                  {trace.total_tokens.toLocaleString()}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}

function TracesLoading() {
  return (
    <div className="space-y-3">
      {Array.from({ length: 5 }).map((_, i) => (
        <div
          key={i}
          className="h-14 animate-pulse rounded-lg bg-card/50"
        />
      ))}
    </div>
  );
}
