"use client";

import { useEffect, useState } from "react";
import { Copy, Key, Plus, Trash2, Check } from "lucide-react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { Organization } from "@/types/api";

interface ApiKeyItem {
  id: string;
  name: string;
  last_used_at: string | null;
  created_at: string;
}

export default function SettingsPage() {
  const [org, setOrg] = useState<Organization | null>(null);
  const [keys, setKeys] = useState<ApiKeyItem[]>([]);
  const [newKeyName, setNewKeyName] = useState("");
  const [createdKey, setCreatedKey] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [copied, setCopied] = useState<string | null>(null);

  useEffect(() => {
    api.getOrg().then(setOrg).catch(() => {});
    loadKeys();
  }, []);

  function loadKeys() {
    api
      .listApiKeys()
      .then((r) => setKeys(r.items))
      .catch(() => {});
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    if (!newKeyName.trim()) return;
    setCreating(true);
    try {
      const res = await api.createApiKey(newKeyName.trim());
      setCreatedKey(res.key);
      setNewKeyName("");
      loadKeys();
    } finally {
      setCreating(false);
    }
  }

  async function handleRevoke(keyId: string) {
    await api.revokeApiKey(keyId);
    loadKeys();
    if (createdKey) setCreatedKey(null);
  }

  function copyToClipboard(text: string, id: string) {
    navigator.clipboard.writeText(text);
    setCopied(id);
    setTimeout(() => setCopied(null), 2000);
  }

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      {/* Org Info */}
      <Card className="bg-card/50">
        <CardHeader className="pb-2 pt-3 px-4">
          <CardTitle className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
            Organization
          </CardTitle>
        </CardHeader>
        <CardContent className="px-4 pb-3">
          {org ? (
            <div className="space-y-1 text-sm">
              <p>
                <span className="text-muted-foreground">Name:</span>{" "}
                {org.name}
              </p>
              <p>
                <span className="text-muted-foreground">Slug:</span>{" "}
                <span className="font-mono text-xs">{org.slug}</span>
              </p>
              <p>
                <span className="text-muted-foreground">Plan:</span>{" "}
                <span className="capitalize">{org.plan}</span>
              </p>
            </div>
          ) : (
            <div className="h-12 animate-pulse rounded bg-card" />
          )}
        </CardContent>
      </Card>

      {/* API Keys */}
      <Card className="bg-card/50">
        <CardHeader className="flex flex-row items-center justify-between pb-2 pt-3 px-4">
          <CardTitle className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
            API Keys
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-4 px-4 pb-4">
          {/* Create form */}
          <form onSubmit={handleCreate} className="flex gap-2">
            <Input
              placeholder="Key name (e.g. production, staging)"
              value={newKeyName}
              onChange={(e) => setNewKeyName(e.target.value)}
              className="h-8 text-xs"
            />
            <Button
              type="submit"
              size="sm"
              className="h-8 shrink-0 text-xs"
              disabled={creating || !newKeyName.trim()}
            >
              <Plus className="mr-1 h-3 w-3" />
              Create
            </Button>
          </form>

          {/* Newly created key — show once */}
          {createdKey && (
            <div className="rounded-md border border-emerald-500/30 bg-emerald-500/5 p-3">
              <p className="mb-1.5 text-xs font-medium text-emerald-400">
                API key created — copy it now, it won&apos;t be shown again:
              </p>
              <div className="flex items-center gap-2">
                <code className="flex-1 rounded bg-black/20 px-2 py-1 font-mono text-xs text-foreground">
                  {createdKey}
                </code>
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-7 shrink-0 text-xs"
                  onClick={() => copyToClipboard(createdKey, "new-key")}
                >
                  {copied === "new-key" ? (
                    <Check className="h-3 w-3 text-emerald-400" />
                  ) : (
                    <Copy className="h-3 w-3" />
                  )}
                </Button>
              </div>
            </div>
          )}

          {/* Key list */}
          <div className="space-y-1.5">
            {keys.map((k) => (
              <div
                key={k.id}
                className="flex items-center justify-between rounded bg-black/10 px-3 py-2"
              >
                <div className="flex items-center gap-2">
                  <Key className="h-3 w-3 text-muted-foreground" />
                  <span className="text-xs font-medium">{k.name}</span>
                  <span className="text-[11px] text-muted-foreground">
                    {k.last_used_at
                      ? `Used ${new Date(k.last_used_at).toLocaleDateString()}`
                      : "Never used"}
                  </span>
                </div>
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-6 text-xs text-muted-foreground hover:text-red-400"
                  onClick={() => handleRevoke(k.id)}
                >
                  <Trash2 className="h-3 w-3" />
                </Button>
              </div>
            ))}
            {keys.length === 0 && (
              <p className="py-4 text-center text-xs text-muted-foreground">
                No API keys yet. Create one to start sending traces.
              </p>
            )}
          </div>
        </CardContent>
      </Card>

      {/* SDK Quickstart */}
      <Card className="bg-card/50">
        <CardHeader className="pb-2 pt-3 px-4">
          <CardTitle className="text-[11px] font-medium uppercase tracking-wider text-muted-foreground">
            SDK Quickstart
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 px-4 pb-4">
          <div>
            <p className="mb-1 text-[11px] text-muted-foreground">
              1. Install the SDK
            </p>
            <div className="flex items-center gap-2">
              <code className="flex-1 rounded bg-black/20 px-2 py-1.5 font-mono text-xs">
                pip install tracq
              </code>
              <Button
                variant="ghost"
                size="sm"
                className="h-7 shrink-0"
                onClick={() =>
                  copyToClipboard("pip install tracq", "pip")
                }
              >
                {copied === "pip" ? (
                  <Check className="h-3 w-3 text-emerald-400" />
                ) : (
                  <Copy className="h-3 w-3" />
                )}
              </Button>
            </div>
          </div>

          <div>
            <p className="mb-1 text-[11px] text-muted-foreground">
              2. Add to your agent
            </p>
            <div className="relative">
              <pre className="rounded bg-black/20 p-3 font-mono text-[11px] leading-relaxed text-muted-foreground">
{`import tracq

tracq.init()  # Auto-detects your framework

# That's it. Traces flow automatically.
# Or use the decorator for explicit control:

from tracq import AsyncLogRun
lr = AsyncLogRun(api_key="YOUR_API_KEY")

@lr.trace("my-agent")
async def handle_request(user_input):
    return await process(user_input)`}
              </pre>
              <Button
                variant="ghost"
                size="sm"
                className="absolute right-1 top-1 h-6"
                onClick={() =>
                  copyToClipboard(
                    `import tracq\n\ntracq.init()  # Auto-detects your framework\n\n# Or use the decorator:\nfrom tracq import AsyncLogRun\nlr = AsyncLogRun(api_key="YOUR_API_KEY")\n\n@lr.trace("my-agent")\nasync def handle_request(user_input):\n    return await process(user_input)`,
                    "snippet",
                  )
                }
              >
                {copied === "snippet" ? (
                  <Check className="h-3 w-3 text-emerald-400" />
                ) : (
                  <Copy className="h-3 w-3" />
                )}
              </Button>
            </div>
          </div>

          <p className="text-[11px] text-muted-foreground">
            Traces will appear in the dashboard within seconds.
          </p>
        </CardContent>
      </Card>
    </div>
  );
}
