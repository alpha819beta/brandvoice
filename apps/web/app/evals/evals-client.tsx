"use client";

import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { api } from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";

interface EvalReport {
  id: string;
  ran_at: string;
  results_md: string;
  summary: Record<string, unknown>;
}

export function EvalsClient() {
  const [report, setReport] = useState<EvalReport | null | "loading" | "missing">("loading");

  useEffect(() => {
    void api
      .latestEval()
      .then((r) => {
        if (!r) setReport("missing");
        else setReport(r as EvalReport);
      })
      .catch(() => setReport("missing"));
  }, []);

  if (report === "loading") {
    return (
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="size-4 animate-spin" /> loading…
      </div>
    );
  }
  if (report === "missing") {
    return (
      <Card>
        <CardHeader>
          <CardTitle>No eval reports yet</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3 text-sm">
          <p>Run the harness from the API:</p>
          <pre className="rounded bg-secondary p-3 font-mono text-xs">
            cd apps/api{"\n"}python -m brandvoice.eval
          </pre>
          <p className="text-muted-foreground">
            5 fixtures shipped: human-baseline, AI-cliché baseline, off-brand human, reel
            human, tells-with-brand-words.
          </p>
        </CardContent>
      </Card>
    );
  }

  const summary = report.summary as {
    total?: number;
    passed?: number;
    prompt_version?: string;
    ai_tells_threshold?: number;
    brand_voice_threshold?: number;
  };

  return (
    <div className="space-y-6">
      <div>
        <div className="text-xs uppercase tracking-wider text-muted-foreground">latest eval</div>
        <div className="text-lg font-medium">{new Date(report.ran_at).toLocaleString()}</div>
      </div>

      <div className="flex flex-wrap gap-2">
        <Badge>prompt: {summary.prompt_version}</Badge>
        <Badge variant="secondary">
          {summary.passed} / {summary.total} passed
        </Badge>
        <Badge variant="outline">
          AI-tells ≥ {summary.ai_tells_threshold}
        </Badge>
        <Badge variant="outline">
          brand-voice ≥ {summary.brand_voice_threshold}
        </Badge>
      </div>

      <Card>
        <CardContent className="pt-6">
          <pre className="whitespace-pre-wrap text-sm leading-relaxed font-mono">
            {report.results_md}
          </pre>
        </CardContent>
      </Card>
    </div>
  );
}
