"use client";

export type RunEvent =
  | { type: "run_started"; run_id: string }
  | { type: "node_started"; node: string }
  | { type: "node_finished"; node: string; latency_ms: number }
  | { type: "node_failed"; node: string; error: string }
  | {
      type: "draft";
      channel: string;
      iteration: number;
      content: string;
      ai_tells_score?: number;
      brand_voice_score?: number;
    }
  | { type: "score"; channel: string; ai_tells_score: number; brand_voice_score: number }
  | { type: "run_completed"; total_cost_usd: number; total_latency_ms: number }
  | { type: "run_failed"; error: string };

export function subscribeRun(
  url: string,
  onEvent: (ev: RunEvent) => void,
  onError?: (err: unknown) => void,
): () => void {
  const es = new EventSource(url);

  es.onmessage = (e) => {
    if (!e.data) return;
    try {
      const parsed = JSON.parse(e.data) as RunEvent;
      onEvent(parsed);
      if (parsed.type === "run_completed" || parsed.type === "run_failed") {
        es.close();
      }
    } catch (err) {
      onError?.(err);
    }
  };

  es.onerror = (err) => {
    onError?.(err);
    es.close();
  };

  return () => es.close();
}
