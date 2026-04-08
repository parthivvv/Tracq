import { cn } from "@/lib/utils";

const STATUS_STYLES: Record<string, string> = {
  ok: "bg-emerald-500/15 text-emerald-500",
  passed: "bg-emerald-500/15 text-emerald-500",
  active: "bg-emerald-500/15 text-emerald-500",
  enforced: "bg-emerald-500/15 text-emerald-500",
  error: "bg-red-500/15 text-red-400",
  failed: "bg-red-500/15 text-red-400",
  timeout: "bg-amber-500/15 text-amber-400",
  warning: "bg-amber-500/15 text-amber-400",
  pending: "bg-blue-500/15 text-blue-400",
  running: "bg-blue-500/15 text-blue-400",
  draft: "bg-muted text-muted-foreground",
  promoted: "bg-violet-500/15 text-violet-400",
  info: "bg-muted text-muted-foreground",
  critical: "bg-red-500/15 text-red-400",
};

export function StatusBadge({
  status,
  className,
}: {
  status: string;
  className?: string;
}) {
  const style = STATUS_STYLES[status] || STATUS_STYLES.info;

  return (
    <span
      className={cn(
        "inline-flex items-center rounded-md px-2 py-0.5 text-[11px] font-medium capitalize",
        style,
        className,
      )}
    >
      {status}
    </span>
  );
}
