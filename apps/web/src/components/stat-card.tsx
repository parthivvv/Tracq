import { Card, CardContent } from "@/components/ui/card";

export function StatCard({
  label,
  value,
  detail,
}: {
  label: string;
  value: string | number;
  detail?: string;
}) {
  return (
    <Card>
      <CardContent className="p-5">
        <p className="text-[12px] font-medium text-muted-foreground">
          {label}
        </p>
        <p className="mt-2 text-[22px] font-semibold tabular-nums tracking-tight leading-none">
          {value}
        </p>
        {detail && (
          <p className="mt-1.5 text-[12px] text-muted-foreground">{detail}</p>
        )}
      </CardContent>
    </Card>
  );
}
