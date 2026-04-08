export default function DashboardLoading() {
  return (
    <div className="space-y-4">
      <div className="h-6 w-32 animate-pulse rounded bg-card/50" />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="h-20 animate-pulse rounded-lg bg-card/50" />
        ))}
      </div>
      <div className="h-64 animate-pulse rounded-lg bg-card/50" />
    </div>
  );
}
