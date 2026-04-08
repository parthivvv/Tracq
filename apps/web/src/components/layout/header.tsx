"use client";

import { usePathname } from "next/navigation";

const PAGE_META: Record<string, { title: string; subtitle?: string }> = {
  "/dashboard": {
    title: "Home",
    subtitle: "Agent health, tests, and recent activity",
  },
  "/dashboard/traces": {
    title: "Traces",
    subtitle: "Production execution traces",
  },
  "/dashboard/agents": {
    title: "Agents",
    subtitle: "Registered AI agents",
  },
  "/dashboard/contracts": {
    title: "Contracts",
    subtitle: "Versioned agent contracts",
  },
  "/dashboard/proactive": {
    title: "Proactive Scenarios",
    subtitle: "Evidence-grounded proactive scenario generation and testing",
  },
  "/dashboard/tests": {
    title: "Test Suites",
    subtitle: "Regression test suites",
  },
  "/dashboard/simulations": {
    title: "Simulations",
    subtitle: "Chaos simulation runner",
  },
  "/dashboard/conversations": {
    title: "Conversations",
    subtitle: "Multi-turn conversation testing with AI personas",
  },
  "/dashboard/autonomous": {
    title: "AI Agents",
    subtitle: "Autonomous root cause analysis, test exploration, and improvement",
  },
  "/dashboard/economics": {
    title: "Economics",
    subtitle: "Cost tracking, spend analytics, and budget monitoring",
  },
  "/dashboard/settings": {
    title: "API Keys",
    subtitle: "Manage access credentials",
  },
  "/dashboard/setup": {
    title: "Get Started",
    subtitle: "Connect your first agent",
  },
};

export function Header() {
  const pathname = usePathname();

  // Match exact or find the closest parent path
  const meta =
    PAGE_META[pathname] ||
    Object.entries(PAGE_META)
      .filter(([key]) => key !== "/dashboard" && pathname.startsWith(key))
      .sort(([a], [b]) => b.length - a.length)[0]?.[1] || {
      title: "Dashboard",
    };

  return (
    <header className="flex h-16 shrink-0 items-center border-b border-border px-8">
      <div>
        <h1 className="text-[15px] font-semibold">{meta.title}</h1>
        {meta.subtitle && (
          <p className="text-[13px] text-muted-foreground">{meta.subtitle}</p>
        )}
      </div>
    </header>
  );
}
