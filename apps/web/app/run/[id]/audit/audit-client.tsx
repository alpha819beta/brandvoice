"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowLeft, ChevronRight } from "lucide-react";
import { api, type AuditTrace, type LlmCallRecord } from "@/lib/api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { formatCost, formatLatency } from "@/lib/utils";

export function AuditClient({ runId }: { runId: string }) {
  const [trace, setTrace] = useState<AuditTrace | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void api
      .getAudit(runId)
      .then(setTrace)
      .catch((e) => setError((e as Error).message));
  }, [runId]);

  if (error) {
    return (
      <div className="rounded-md border border-red-500/30 bg-red-500/10 p-4 text-sm">
        {error}
      </div>
    );
  }
  if (!trace) {
    return <div className="text-sm text-muted-foreground">loading audit trace…</div>;
  }

  const totalCalls = trace.nodes.reduce((acc, n) => acc + n.llm_calls.length, 0);
  const totalCost = trace.run.total_cost_usd;
  const totalTokens = trace.run.total_tokens;
  const fallbacks = trace.nodes.flatMap((n) =>
    n.llm_calls.filter((c) => c.fallback_from),
  );
  const errors = trace.nodes.flatMap((n) => n.llm_calls.filter((c) => c.error));

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <div className="text-xs uppercase tracking-wider text-muted-foreground">audit</div>
          <div className="text-lg font-medium">{trace.run.brief_text}</div>
        </div>
        <Button asChild variant="outline" size="sm">
          <Link href={`/run/${runId}`}>
            <ArrowLeft className="size-4" /> back to run
          </Link>
        </Button>
      </div>

      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-base">summary</CardTitle>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-2 sm:grid-cols-5 gap-3 text-sm">
            <Stat label="status" value={<Badge variant={trace.run.status === "completed" ? "success" : trace.run.status === "failed" ? "destructive" : "secondary"}>{trace.run.status}</Badge>} />
            <Stat label="llm calls" value={totalCalls} />
            <Stat label="total tokens" value={totalTokens.toLocaleString()} />
            <Stat label="total cost" value={formatCost(totalCost)} />
            <Stat label="total latency" value={formatLatency(trace.run.total_latency_ms)} />
          </div>
          {(fallbacks.length > 0 || errors.length > 0) && (
            <div className="mt-4 flex flex-wrap gap-2">
              {fallbacks.length > 0 && (
                <Badge variant="warning">
                  {fallbacks.length} fallback{fallbacks.length === 1 ? "" : "s"}
                </Badge>
              )}
              {errors.length > 0 && (
                <Badge variant="destructive">
                  {errors.length} error{errors.length === 1 ? "" : "s"}
                </Badge>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      <div className="space-y-3">
        {trace.nodes.map((node) => (
          <Card key={node.id}>
            <CardHeader className="pb-2">
              <div className="flex items-center justify-between">
                <CardTitle className="text-sm font-mono">{node.node_name}</CardTitle>
                <div className="flex gap-2 items-center text-xs text-muted-foreground">
                  <span>{formatLatency(node.latency_ms)}</span>
                  <Badge
                    variant={
                      node.status === "completed"
                        ? "success"
                        : node.status === "failed"
                        ? "destructive"
                        : "secondary"
                    }
                  >
                    {node.status}
                  </Badge>
                </div>
              </div>
            </CardHeader>
            <CardContent>
              {node.llm_calls.length === 0 ? (
                <div className="text-xs text-muted-foreground">no llm calls</div>
              ) : (
                <ul className="divide-y divide-border">
                  {node.llm_calls.map((call) => (
                    <CallRow key={call.id} call={call} />
                  ))}
                </ul>
              )}
            </CardContent>
          </Card>
        ))}
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <div className="text-[10px] uppercase tracking-wider text-muted-foreground">{label}</div>
      <div className="font-mono text-sm">{value}</div>
    </div>
  );
}

function CallRow({ call }: { call: LlmCallRecord }) {
  const [open, setOpen] = useState(false);
  return (
    <li className="py-2">
      <button
        onClick={() => setOpen((o) => !o)}
        className="w-full flex items-center justify-between gap-3 text-sm hover:bg-accent/50 rounded px-2 py-1"
      >
        <div className="flex items-center gap-2 min-w-0">
          <ChevronRight
            className={`size-3 transition-transform ${open ? "rotate-90" : ""}`}
          />
          <Badge variant={call.fallback_from ? "warning" : "secondary"}>{call.provider}</Badge>
          <span className="font-mono text-xs truncate">{call.model}</span>
          {call.fallback_from && (
            <span className="text-xs text-muted-foreground">
              ← fallback from {call.fallback_from}
            </span>
          )}
          {call.error && <Badge variant="destructive">error</Badge>}
        </div>
        <div className="flex gap-3 text-xs text-muted-foreground font-mono shrink-0">
          <span>{call.prompt_tokens}+{call.completion_tokens}t</span>
          <span>{formatCost(call.cost_usd)}</span>
          <span>{formatLatency(call.latency_ms)}</span>
        </div>
      </button>
      {open && (
        <div className="mt-2 grid gap-3 px-6 text-xs">
          {call.error && (
            <div className="rounded-md border border-red-500/30 bg-red-500/10 p-2 text-red-700 dark:text-red-300">
              {call.error}
            </div>
          )}
          <div>
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground mb-1">
              prompt
            </div>
            <pre className="rounded bg-secondary/40 p-2 overflow-auto max-h-72">
              {JSON.stringify(call.prompt, null, 2)}
            </pre>
          </div>
          <div>
            <div className="text-[10px] uppercase tracking-wider text-muted-foreground mb-1">
              response
            </div>
            <pre className="rounded bg-secondary/40 p-2 overflow-auto max-h-72">
              {JSON.stringify(call.response, null, 2)}
            </pre>
          </div>
        </div>
      )}
    </li>
  );
}
