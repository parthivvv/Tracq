"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  Bot,
  BookOpen,
  BrainCircuit,
  DollarSign,
  FileText,
  FlaskConical,
  Key,
  LayoutDashboard,
  LogOut,
  MessageSquare,
  Sparkles,
  Zap,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useAuth } from "@/lib/auth";

type NavSection = {
  label?: string;
  items: {
    name: string;
    href: string;
    icon: React.ComponentType<{ className?: string; strokeWidth?: number }>;
  }[];
};

const SECTIONS: NavSection[] = [
  {
    items: [{ name: "Home", href: "/dashboard", icon: LayoutDashboard }],
  },
  {
    label: "Observe",
    items: [
      { name: "Traces", href: "/dashboard/traces", icon: Activity },
      { name: "Agents", href: "/dashboard/agents", icon: Bot },
      { name: "Contracts", href: "/dashboard/contracts", icon: FileText },
    ],
  },
  {
    label: "Test",
    items: [
      { name: "Proactive", href: "/dashboard/proactive", icon: Sparkles },
      { name: "Test Suites", href: "/dashboard/tests", icon: FlaskConical },
      { name: "Simulations", href: "/dashboard/simulations", icon: Zap },
      { name: "Conversations", href: "/dashboard/conversations", icon: MessageSquare },
    ],
  },
  {
    label: "Automate",
    items: [
      {
        name: "AI Agents",
        href: "/dashboard/autonomous",
        icon: BrainCircuit,
      },
    ],
  },
  {
    label: "Finance",
    items: [
      { name: "Economics", href: "/dashboard/economics", icon: DollarSign },
    ],
  },
];

export function Sidebar() {
  const pathname = usePathname();
  const { logout } = useAuth();

  return (
    <aside className="flex h-full w-[240px] shrink-0 flex-col border-r border-sidebar-border bg-sidebar">
      <div className="flex h-16 items-center px-6">
        <Link href="/dashboard" className="flex items-center gap-2">
          <span className="text-[17px] font-bold tracking-[-0.02em]">
            Tracq
          </span>
        </Link>
      </div>

      <nav className="flex-1 overflow-y-auto px-3">
        {SECTIONS.map((section, si) => (
          <div key={si} className={si > 0 ? "mt-6" : ""}>
            {section.label && (
              <p className="mb-2 px-3 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                {section.label}
              </p>
            )}
            <div className="space-y-0.5">
              {section.items.map((item) => {
                const active =
                  pathname === item.href ||
                  (item.href !== "/dashboard" &&
                    pathname.startsWith(item.href));

                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    className={cn(
                      "flex items-center gap-3 rounded-lg px-3 py-[9px] text-[13.5px] transition-colors",
                      active
                        ? "bg-accent font-medium text-foreground"
                        : "text-muted-foreground hover:bg-accent/60 hover:text-foreground",
                    )}
                  >
                    <item.icon
                      className="h-[18px] w-[18px]"
                      strokeWidth={1.6}
                    />
                    {item.name}
                  </Link>
                );
              })}
            </div>
          </div>
        ))}
      </nav>

      <div className="border-t border-sidebar-border px-3 py-3">
        <Link
          href="/dashboard/setup"
          className={cn(
            "flex items-center gap-3 rounded-lg px-3 py-[9px] text-[13.5px] transition-colors",
            pathname === "/dashboard/setup"
              ? "bg-accent font-medium text-foreground"
              : "text-muted-foreground hover:bg-accent/60 hover:text-foreground",
          )}
        >
          <BookOpen className="h-[18px] w-[18px]" strokeWidth={1.6} />
          Get Started
        </Link>
        <Link
          href="/dashboard/settings"
          className={cn(
            "flex items-center gap-3 rounded-lg px-3 py-[9px] text-[13.5px] transition-colors",
            pathname === "/dashboard/settings"
              ? "bg-accent font-medium text-foreground"
              : "text-muted-foreground hover:bg-accent/60 hover:text-foreground",
          )}
        >
          <Key className="h-[18px] w-[18px]" strokeWidth={1.6} />
          API Keys
        </Link>
        <button
          onClick={logout}
          className="flex w-full items-center gap-3 rounded-lg px-3 py-[9px] text-[13.5px] text-muted-foreground transition-colors hover:bg-accent/60 hover:text-foreground"
        >
          <LogOut className="h-[18px] w-[18px]" strokeWidth={1.6} />
          Log out
        </button>
      </div>
    </aside>
  );
}
