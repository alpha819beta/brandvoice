"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { CheckCircle2, Circle, Clock, ScrollText, X, XCircle } from "lucide-react";

import {
  api,
  type DraftRecord,
  type RunDetail,
} from "@/lib/api";
import { subscribeRun, type RunEvent } from "@/lib/sse";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  cn,
  formatCost,
  formatLatency,
  formatScore,
  scoreColor,
} from "@/lib/utils";

const KNOWN_NODES = [
  "brief_parser",
  "retrieve",
  "channel_planner",
  "linkedin_writer",
  "reel_writer",
  "score",
  "rewriter",
  "finalize",
];

interface LiveNodeState {
  status: "idle" | "running" | "completed" | "failed";
  latency_ms?: number;
  error?: string;
}

export function RunClient({ runId }: { runId: string }) {
  const [run, setRun] = useState<RunDetail | null>(null);
  const [liveNodes, setLiveNodes] = useState<Record<string, LiveNodeState>>({});
  const [liveDrafts, setLiveDrafts] = useState<
    Record<string, { iteration: number; content: string; ai?: number; bv?: number }[]>
  >({});
  const [completed, setCompleted] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    void api.getRun(runId).then((r) => {
      if (!cancelled) {
        setRun(r);
        if (r.status === "completed") setCompleted(true);
        if (r.status === "failed") setFailed(r.error || "run failed");
      }
    });

    const unsub = subscribeRun(api.streamUrl(runId), (ev: RunEvent) => {
      if (cancelled) return;
      switch (ev.type) {
        case "node_started":
          setLiveNodes((prev) => ({ ...prev, [ev.node]: { status: "running" } }));
          break;
        case "node_finished":
          setLiveNodes((prev) => ({
            ...prev,
            [ev.node]: { status: "completed", latency_ms: ev.latency_ms },
          }));
          break;
        case "node_failed":
          setLiveNodes((prev) => ({
            ...prev,
            [ev.node]: { status: "failed", error: ev.error },
          }));
          break;
        case "draft": {
          const channel = ev.channel;
          const iteration = ev.iteration;
          setLiveDrafts((prev) => {
            const existing = prev[channel] ?? [];
            const idx = existing.findIndex((d) => d.iteration === iteration);
            const updated =
              idx >= 0
                ? existing.map((d, i) =>
                    i === idx
                      ? {
                          ...d,
                          content: ev.content,
                          ai: ev.ai_tells_score,
                          bv: ev.brand_voice_score,
                        }
                      : d,
                  )
                : [
                    ...existing,
                    {
                      iteration,
                      content: ev.content,
                      ai: ev.ai_tells_score,
                      bv: ev.brand_voice_score,
                    },
                  ];
            return { ...prev, [channel]: updated };
          });
          break;
        }
        case "run_completed":
          setCompleted(true);
          void api.getRun(runId).then((r) => !cancelled && setRun(r));
          break;
        case "run_failed":
          setFailed(ev.error);
          void api.getRun(runId).then((r) => !cancelled && setRun(r));
          break;
      }
    });

    return () => {
      cancelled = true;
      unsub();
    };
  }, [runId]);

  // Sync DB nodes into live state if we joined late
  useEffect(() => {
    if (!run) return;
    setLiveNodes((prev) => {
      const next = { ...prev };
      for (const n of run.nodes) {
        if (!next[n.node_name] || next[n.node_name].status === "idle") {
          next[n.node_name] = {
            status: n.status === "running" ? "running" : (n.status as LiveNodeState["status"]),
            latency_ms: n.latency_ms,
            error: n.error ?? undefined,
          };
        }
      }
      return next;
    });
  }, [run]);

  const progress = useMemo(() => {
    const done = Object.values(liveNodes).filter((s) => s.status === "completed").length;
    const total = KNOWN_NODES.length;
    return Math.round((done / total) * 100);
  }, [liveNodes]);

  const channels = useMemo(() => {
    const merged: Record<
      string,
      { iteration: number; content: string; ai?: number; bv?: number; fromDb?: DraftRecord }[]
    > = {};
    for (const [ch, list] of Object.entries(liveDrafts)) {
      merged[ch] = [...list];
    }
    if (run) {
      for (const d of run.drafts) {
        merged[d.channel] = merged[d.channel] ?? [];
        const idx = merged[d.channel].findIndex((x) => x.iteration === d.iteration);
        const entry = {
          iteration: d.iteration,
          content: d.content,
          ai: d.ai_tells_score ?? undefined,
          bv: d.brand_voice_score ?? undefined,
          fromDb: d,
        };
        if (idx >= 0) merged[d.channel][idx] = entry;
        else merged[d.channel].push(entry);
      }
    }
    for (const k of Object.keys(merged)) {
      merged[k].sort((a, b) => a.iteration - b.iteration);
    }
    return merged;
  }, [liveDrafts, run]);

  const channelKeys = Object.keys(channels).length
    ? Object.keys(channels)
    : ["linkedin", "reel"];

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <div className="text-xs uppercase tracking-wider text-muted-foreground">brief</div>
          <div className="text-lg font-medium">{run?.brief_text ?? "…"}</div>
        </div>
        <div className="flex gap-2">
          <Button asChild variant="outline" size="sm">
            <Link href={`/run/${runId}/audit`}>
              <ScrollText className="size-4" /> audit
            </Link>
          </Button>
          <Button asChild variant="ghost" size="sm">
            <Link href="/">new run</Link>
          </Button>
        </div>
      </div>

      <Card>
        <CardHeader className="pb-2">
          <div className="flex items-center justify-between">
            <CardTitle className="text-base">agent progress</CardTitle>
            {failed ? (
              <Badge variant="destructive">failed</Badge>
            ) : completed ? (
              <Badge variant="success">completed</Badge>
            ) : (
              <Badge variant="secondary">running</Badge>
            )}
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <Progress value={progress} />
          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2">
            {KNOWN_NODES.map((n) => {
              const s = liveNodes[n]?.status ?? "idle";
              const ms = liveNodes[n]?.latency_ms;
              return (
                <div
                  key={n}
                  className={cn(
                    "rounded-md border p-2 text-xs flex flex-col gap-1",
                    s === "completed" && "border-emerald-500/40 bg-emerald-500/5",
                    s === "running" && "border-amber-500/40 bg-amber-500/10 animate-pulse",
                    s === "failed" && "border-red-500/40 bg-red-500/10",
                  )}
                >
                  <div className="flex items-center gap-1">
                    {s === "completed" ? (
                      <CheckCircle2 className="size-3 text-emerald-600" />
                    ) : s === "running" ? (
                      <Clock className="size-3 text-amber-600" />
                    ) : s === "failed" ? (
                      <XCircle className="size-3 text-red-600" />
                    ) : (
                      <Circle className="size-3 text-muted-foreground" />
                    )}
                    <span className="font-mono">{n}</span>
                  </div>
                  {ms !== undefined && (
                    <div className="text-muted-foreground">{formatLatency(ms)}</div>
                  )}
                </div>
              );
            })}
          </div>

          {run && (run.total_cost_usd > 0 || completed) && (
            <div className="flex flex-wrap gap-4 text-sm">
              <div>
                <span className="text-muted-foreground">cost:</span>{" "}
                <span className="font-mono">{formatCost(run.total_cost_usd)}</span>
              </div>
              <div>
                <span className="text-muted-foreground">tokens:</span>{" "}
                <span className="font-mono">{run.total_tokens.toLocaleString()}</span>
              </div>
              <div>
                <span className="text-muted-foreground">latency:</span>{" "}
                <span className="font-mono">{formatLatency(run.total_latency_ms)}</span>
              </div>
              <div>
                <span className="text-muted-foreground">llm calls:</span>{" "}
                <span className="font-mono">
                  {run.nodes.reduce((acc, n) => acc + n.llm_call_count, 0)}
                </span>
              </div>
            </div>
          )}

          {failed && (
            <div className="rounded-md border border-red-500/30 bg-red-500/10 p-3 text-sm text-red-700 dark:text-red-300">
              {failed}
            </div>
          )}
        </CardContent>
      </Card>

      <Tabs defaultValue={channelKeys[0]} className="w-full">
        <TabsList className="grid grid-cols-2 max-w-md">
          {channelKeys.map((c) => (
            <TabsTrigger key={c} value={c} className="capitalize">
              {c}
            </TabsTrigger>
          ))}
        </TabsList>

        {channelKeys.map((c) => {
          const drafts = channels[c] ?? [];
          if (drafts.length === 0) {
            return (
              <TabsContent key={c} value={c}>
                <Card>
                  <CardContent className="py-12 text-center text-sm text-muted-foreground">
                    waiting for first draft…
                  </CardContent>
                </Card>
              </TabsContent>
            );
          }
          const finalDraft = drafts.find((x) => x.fromDb?.is_final);
          const defaultIter =
            finalDraft?.iteration ?? drafts[drafts.length - 1].iteration;
          return (
            <TabsContent key={c} value={c}>
              <Tabs defaultValue={String(defaultIter)}>
                <TabsList>
                  {drafts.map((d) => (
                    <TabsTrigger key={d.iteration} value={String(d.iteration)}>
                      iter {d.iteration}
                      {d.fromDb?.is_final && " · final"}
                    </TabsTrigger>
                  ))}
                </TabsList>
                {drafts.map((d) => (
                  <TabsContent key={d.iteration} value={String(d.iteration)}>
                    <DraftCard d={d} />
                  </TabsContent>
                ))}
              </Tabs>
            </TabsContent>
          );
        })}
      </Tabs>
    </div>
  );
}

type Flag = { span?: string; reason?: string; severity?: string };

function getFlags(d: DraftCardProps["d"]): Flag[] {
  const findings = d.fromDb?.ai_tells_findings as { flags?: Flag[] } | null | undefined;
  return findings?.flags ?? [];
}

function flagSpanCandidates(span: string | undefined): string[] {
  if (!span) return [];
  return span
    .split(",")
    .map((s) => s.trim())
    .filter((s) => s.length >= 3);
}

function flagHasInlineMatch(content: string, span: string | undefined): boolean {
  const candidates = flagSpanCandidates(span);
  if (!candidates.length) return false;
  const lower = content.toLowerCase();
  return candidates.some((c) => lower.includes(c.toLowerCase()));
}

interface DraftCardProps {
  d: {
    iteration: number;
    content: string;
    ai?: number;
    bv?: number;
    fromDb?: DraftRecord;
  };
}

function DraftCard({ d }: DraftCardProps) {
  const flags = getFlags(d);
  const [activeFlagIdx, setActiveFlagIdx] = useState<number | null>(null);
  const [highlightSignal, setHighlightSignal] = useState(0);

  const activeSpans =
    activeFlagIdx !== null ? flagSpanCandidates(flags[activeFlagIdx]?.span) : [];

  const flagsWithMeta = useMemo(
    () =>
      flags.map((f) => ({
        ...f,
        hasMatch: flagHasInlineMatch(d.content, f.span),
      })),
    [flags, d.content],
  );

  function onFlagClick(i: number) {
    setActiveFlagIdx((cur) => (cur === i ? null : i));
    setHighlightSignal((s) => s + 1);
  }

  return (
    <Card>
      <CardHeader className="pb-2">
        <div className="flex items-center gap-3">
          <div className="text-sm">
            <span className="text-muted-foreground">AI-tells:</span>{" "}
            <span className={cn("font-mono", scoreColor(d.ai))}>
              {formatScore(d.ai)}
            </span>
          </div>
          <div className="text-sm">
            <span className="text-muted-foreground">brand-voice:</span>{" "}
            <span className={cn("font-mono", scoreColor(d.bv))}>
              {formatScore(d.bv)}
            </span>
          </div>
          {d.fromDb?.is_final && <Badge variant="success">final</Badge>}
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <HighlightedDraft
          content={d.content}
          activeSpans={activeSpans}
          signal={highlightSignal}
        />

        {flags.length > 0 ? (
          <div className="rounded-md border border-border p-3 text-sm">
            <div className="flex items-center justify-between mb-2">
              <div className="font-medium">
                critic flags · {flags.length}
                <span className="ml-2 font-normal text-xs text-muted-foreground">
                  click a flag to highlight it in the draft
                </span>
              </div>
              {activeFlagIdx !== null && (
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-6 px-2 text-xs"
                  onClick={() => setActiveFlagIdx(null)}
                >
                  <X className="size-3" /> clear
                </Button>
              )}
            </div>
            <ul className="space-y-1">
              {flagsWithMeta.map((f, i) => {
                const isActive = activeFlagIdx === i;
                return (
                  <li key={i}>
                    <button
                      onClick={() => onFlagClick(i)}
                      disabled={!f.hasMatch}
                      className={cn(
                        "w-full text-left flex flex-wrap items-center gap-2 rounded px-2 py-1 text-xs transition-colors",
                        isActive
                          ? "bg-amber-500/15 ring-1 ring-amber-500/40"
                          : f.hasMatch
                          ? "hover:bg-accent cursor-pointer"
                          : "opacity-70 cursor-default",
                      )}
                    >
                      <Badge
                        variant={
                          f.severity === "high"
                            ? "destructive"
                            : f.severity === "medium"
                            ? "warning"
                            : "secondary"
                        }
                      >
                        {f.severity ?? "?"}
                      </Badge>
                      <span className="font-mono">{f.span}</span>
                      <span className="text-muted-foreground">— {f.reason}</span>
                      {!f.hasMatch && (
                        <Badge variant="outline" className="ml-auto text-[10px]">
                          categorical
                        </Badge>
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}

interface HighlightedDraftProps {
  content: string;
  activeSpans: string[];
  signal: number;
}

function HighlightedDraft({ content, activeSpans, signal }: HighlightedDraftProps) {
  const firstMatchRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    firstMatchRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
  }, [signal]);

  if (!activeSpans.length) {
    return (
      <pre className="whitespace-pre-wrap font-sans text-sm leading-relaxed">
        {content}
      </pre>
    );
  }

  const escaped = activeSpans.map((s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const re = new RegExp(`(${escaped.join("|")})`, "gi");
  const parts = content.split(re);
  const lowerSet = new Set(activeSpans.map((s) => s.toLowerCase()));

  let assigned = false;
  return (
    <pre className="whitespace-pre-wrap font-sans text-sm leading-relaxed">
      {parts.map((part, i) => {
        const isMatch = lowerSet.has(part.toLowerCase());
        if (!isMatch) return <span key={i}>{part}</span>;
        const setRef = !assigned;
        if (setRef) assigned = true;
        return (
          <mark
            key={i}
            ref={setRef ? firstMatchRef : null}
            className="rounded px-0.5 bg-amber-300/70 dark:bg-amber-400/30 text-foreground"
          >
            {part}
          </mark>
        );
      })}
    </pre>
  );
}
