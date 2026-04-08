import Link from "next/link";
import { Button } from "@/components/ui/button";
import {
  FileText,
  FlaskConical,
  GitPullRequest,
  Activity,
  Shield,
  Zap,
} from "lucide-react";

export default function LandingPage() {
  return (
    <div className="flex min-h-screen flex-col bg-background">
      <header className="flex h-16 items-center justify-between border-b border-border px-8">
        <Link href="/" className="text-[17px] font-bold tracking-[-0.02em]">
          Tracq
        </Link>
        <div className="flex items-center gap-3">
          <Link href="/login">
            <Button variant="ghost" size="sm">
              Log in
            </Button>
          </Link>
          <Link href="/signup">
            <Button size="sm">Get started</Button>
          </Link>
        </div>
      </header>

      <section className="flex flex-1 flex-col items-center px-8 pb-24 pt-24">
        <div className="mx-auto max-w-[560px] text-center">
          <h1 className="text-[40px] font-bold leading-[1.1] tracking-[-0.03em]">
            QA platform for
            <br />
            AI agents
          </h1>
          <p className="mx-auto mt-5 max-w-[440px] text-[15px] leading-[1.6] text-muted-foreground">
            Tracq builds regression test suites from production traces, runs
            chaos simulations with real LLM calls, and blocks PRs that regress.
          </p>
          <div className="mt-8 flex items-center justify-center gap-3">
            <Link href="/signup">
              <Button size="lg">Start for free</Button>
            </Link>
            <Link href="/dashboard">
              <Button variant="outline" size="lg">
                View demo
              </Button>
            </Link>
          </div>
        </div>

        <div className="mx-auto mt-20 w-full max-w-[520px]">
          <div className="overflow-hidden rounded-xl border border-border bg-card shadow-sm">
            <div className="border-b border-border px-5 py-3">
              <span className="text-[12px] text-muted-foreground">
                agent.py
              </span>
            </div>
            <pre className="p-5 font-mono text-[13px] leading-[1.8] text-foreground/80">
              <code>
                <span className="text-muted-foreground">import</span> tracq
                {"\n"}
                tracq.init()
                {"\n\n"}
                <span className="text-muted-foreground">
                  # Works with LangChain, OpenAI, Anthropic, CrewAI
                </span>
                {"\n"}
                <span className="text-muted-foreground">
                  # Traces flow automatically. No manual instrumentation.
                </span>
              </code>
            </pre>
          </div>
          <p className="mt-4 text-center text-[13px] text-muted-foreground">
            Two lines. Any framework. Zero config.
          </p>
        </div>

        <div className="mx-auto mt-24 grid max-w-[760px] grid-cols-1 gap-px overflow-hidden rounded-xl border border-border bg-border sm:grid-cols-2 lg:grid-cols-3">
          <Feature
            icon={Activity}
            title="Auto-instrumented traces"
            description="Full execution context captured from any agent framework automatically."
          />
          <Feature
            icon={FlaskConical}
            title="Chaos simulation"
            description="Real LLM calls with faulted tool responses. Tests agent resilience."
          />
          <Feature
            icon={FileText}
            title="Agent contracts"
            description="Auto-inferred behavior contracts. Versioned. Git-native."
          />
          <Feature
            icon={Shield}
            title="Regression tests"
            description="Every failure becomes a test. Auto-compiled. Auto-deduplicated."
          />
          <Feature
            icon={GitPullRequest}
            title="PR gate"
            description="Block merges that regress agent behavior. Explainable."
          />
          <Feature
            icon={Zap}
            title="World model"
            description="Temporal knowledge graph that learns failure patterns over time."
          />
        </div>
      </section>

      <footer className="flex h-16 items-center justify-center border-t border-border text-[12px] text-muted-foreground">
        Tracq
      </footer>
    </div>
  );
}

function Feature({
  icon: Icon,
  title,
  description,
}: {
  icon: React.ComponentType<{ className?: string; strokeWidth?: number }>;
  title: string;
  description: string;
}) {
  return (
    <div className="bg-card p-6">
      <Icon className="h-5 w-5 text-foreground/60" strokeWidth={1.5} />
      <h3 className="mt-3 text-[14px] font-medium">{title}</h3>
      <p className="mt-1.5 text-[13px] leading-[1.5] text-muted-foreground">
        {description}
      </p>
    </div>
  );
}
