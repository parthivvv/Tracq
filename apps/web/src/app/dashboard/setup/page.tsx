"use client";

import { useState } from "react";
import { Check, Copy, Terminal } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";

const FRAMEWORKS = [
  {
    id: "auto",
    name: "Any framework",
    subtitle: "Auto-detects LangChain, OpenAI, Anthropic, CrewAI",
    code: `pip install tracq

# Add to the top of your main.py
import tracq
tracq.init()

# That's it. Traces flow automatically.`,
  },
  {
    id: "langchain",
    name: "LangChain / LangGraph",
    subtitle: "Auto-instrumented via OpenInference",
    code: `pip install "tracq[langchain]"

import tracq
tracq.init()

# Your existing LangChain code works unchanged.
# Every chain, tool, and LLM call is traced automatically.`,
  },
  {
    id: "openai",
    name: "OpenAI SDK",
    subtitle: "Function calling, assistants, chat completions",
    code: `pip install "tracq[openai]"

import tracq
tracq.init()

# All openai.ChatCompletion.create() calls are traced.
# Function calls and tool use captured with full context.`,
  },
  {
    id: "anthropic",
    name: "Anthropic SDK",
    subtitle: "Claude tool use, extended thinking",
    code: `pip install "tracq[anthropic]"

import tracq
tracq.init()

# All anthropic.messages.create() calls are traced.
# Tool use, thinking blocks, and streaming captured.`,
  },
  {
    id: "manual",
    name: "Custom agent",
    subtitle: "Full control with async decorator",
    code: `pip install tracq

from tracq import AsyncLogRun

lr = AsyncLogRun(api_key="YOUR_API_KEY")

@lr.trace("my-agent", system_prompt="You are...")
async def handle(user_input: str) -> str:
    lr.tool_call("search", input={"q": user_input})
    lr.llm_call("gpt-4o", prompt_tokens=500)
    return "response"`,
  },
];

export default function SetupPage() {
  const [selected, setSelected] = useState("auto");
  const [copied, setCopied] = useState(false);

  const framework = FRAMEWORKS.find((f) => f.id === selected) || FRAMEWORKS[0];

  function copyCode() {
    navigator.clipboard.writeText(framework.code);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }

  return (
    <div className="mx-auto max-w-[640px] space-y-8">
      <div>
        <h2 className="text-[18px] font-semibold tracking-[-0.01em]">
          Get started
        </h2>
        <p className="mt-1 text-[13px] text-muted-foreground">
          Connect your AI agent in under 5 minutes. Pick your framework below.
        </p>
      </div>

      {/* Step 1: Choose framework */}
      <div>
        <p className="mb-3 text-[12px] font-medium text-muted-foreground">
          Step 1 — Choose your framework
        </p>
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {FRAMEWORKS.map((fw) => (
            <button
              key={fw.id}
              onClick={() => setSelected(fw.id)}
              className={`rounded-lg border p-3 text-left transition-all ${
                selected === fw.id
                  ? "border-primary bg-primary/5"
                  : "border-border hover:border-primary/30 hover:bg-accent/50"
              }`}
            >
              <p className="text-[13px] font-medium">{fw.name}</p>
              <p className="mt-0.5 text-[11px] text-muted-foreground">
                {fw.subtitle}
              </p>
            </button>
          ))}
        </div>
      </div>

      {/* Step 2: Install and configure */}
      <div>
        <p className="mb-3 text-[12px] font-medium text-muted-foreground">
          Step 2 — Install and add to your code
        </p>
        <Card>
          <CardContent className="relative p-0">
            <div className="flex items-center justify-between border-b border-border px-4 py-2.5">
              <div className="flex items-center gap-2">
                <Terminal className="h-3.5 w-3.5 text-muted-foreground" />
                <span className="text-[11px] text-muted-foreground">
                  {framework.name}
                </span>
              </div>
              <Button
                variant="ghost"
                size="sm"
                className="h-7 text-[11px]"
                onClick={copyCode}
              >
                {copied ? (
                  <Check className="mr-1 h-3 w-3 text-emerald-500" />
                ) : (
                  <Copy className="mr-1 h-3 w-3" />
                )}
                {copied ? "Copied" : "Copy"}
              </Button>
            </div>
            <pre className="overflow-x-auto p-5 font-mono text-[12px] leading-[1.7] text-foreground/80">
              {framework.code}
            </pre>
          </CardContent>
        </Card>
      </div>

      {/* Step 3: Set env vars */}
      <div>
        <p className="mb-3 text-[12px] font-medium text-muted-foreground">
          Step 3 — Set your environment variables
        </p>
        <Card>
          <CardContent className="p-5">
            <pre className="font-mono text-[12px] leading-[1.7] text-foreground/80">
              {`export TRACQ_API_KEY=lr_your_key_here
export TRACQ_BASE_URL=https://tracq.dev`}
            </pre>
            <p className="mt-3 text-[12px] text-muted-foreground">
              Get your API key from{" "}
              <a
                href="/dashboard/settings"
                className="font-medium text-primary hover:underline"
              >
                Settings
              </a>
              .
            </p>
          </CardContent>
        </Card>
      </div>

      {/* Step 4: Run */}
      <div>
        <p className="mb-3 text-[12px] font-medium text-muted-foreground">
          Step 4 — Run your agent
        </p>
        <Card>
          <CardContent className="p-5">
            <p className="text-[13px]">
              Run your agent normally. Traces will appear in your{" "}
              <a
                href="/dashboard/traces"
                className="font-medium text-primary hover:underline"
              >
                dashboard
              </a>{" "}
              within seconds.
            </p>
            <p className="mt-2 text-[12px] text-muted-foreground">
              Failed traces automatically become regression tests. Contracts are
              inferred from your production behavior. No additional setup
              needed.
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
