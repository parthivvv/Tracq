"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { FileText } from "lucide-react";
import { api } from "@/lib/api";
import { StatusBadge } from "@/components/status-badge";
import { EmptyState } from "@/components/empty-state";
import type { Contract } from "@/types/api";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

export default function ContractsPage() {
  const [contracts, setContracts] = useState<Contract[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api
      .listContracts()
      .then((r) => setContracts(r.items))
      .catch(() => {})
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div className="space-y-3">
        {Array.from({ length: 3 }).map((_, i) => (
          <div key={i} className="h-14 animate-pulse rounded-lg bg-card/50" />
        ))}
      </div>
    );
  }

  if (contracts.length === 0) {
    return (
      <EmptyState
        icon={FileText}
        title="No contracts yet"
        description="Contracts are auto-inferred from production traces. Start sending traces to generate your first Agent Contract."
      />
    );
  }

  return (
    <div className="space-y-4">
      <p className="text-xs text-muted-foreground">
        {contracts.length} contract version{contracts.length !== 1 && "s"}
      </p>

      <div className="rounded-lg border border-border/50">
        <Table>
          <TableHeader>
            <TableRow className="hover:bg-transparent">
              <TableHead className="w-20 text-[11px]">Version</TableHead>
              <TableHead className="w-20 text-[11px]">Status</TableHead>
              <TableHead className="text-[11px]">Agent</TableHead>
              <TableHead className="text-[11px]">Change Summary</TableHead>
              <TableHead className="text-right text-[11px]">
                Inferred From
              </TableHead>
              <TableHead className="text-right text-[11px]">Created</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {contracts.map((c) => (
              <TableRow key={c.id} className="group">
                <TableCell className="font-mono text-xs tabular-nums">
                  v{c.version}
                </TableCell>
                <TableCell>
                  <StatusBadge status={c.status} />
                </TableCell>
                <TableCell className="font-mono text-[11px] text-muted-foreground">
                  {c.agent_id.slice(0, 8)}
                </TableCell>
                <TableCell>
                  <Link
                    href={`/dashboard/contracts/${c.id}`}
                    className="text-xs group-hover:text-primary"
                  >
                    {c.change_summary || "—"}
                  </Link>
                </TableCell>
                <TableCell className="text-right text-xs tabular-nums text-muted-foreground">
                  {c.inferred_from_traces} traces
                </TableCell>
                <TableCell className="text-right text-[11px] text-muted-foreground">
                  {new Date(c.created_at).toLocaleDateString()}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  );
}
