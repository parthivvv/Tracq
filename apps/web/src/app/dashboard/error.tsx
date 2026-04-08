"use client";

import { AlertCircle } from "lucide-react";
import { Button } from "@/components/ui/button";

export default function DashboardError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <div className="flex flex-col items-center justify-center py-20 text-center">
      <AlertCircle className="h-8 w-8 text-red-400" />
      <h2 className="mt-3 text-sm font-medium">Something went wrong</h2>
      <p className="mt-1 max-w-sm text-xs text-muted-foreground">
        {error.message || "An unexpected error occurred."}
      </p>
      <Button
        variant="outline"
        size="sm"
        className="mt-4 h-7 text-xs"
        onClick={reset}
      >
        Try again
      </Button>
    </div>
  );
}
