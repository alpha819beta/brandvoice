"use client";

const BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  constructor(public status: number, message: string, public body?: unknown) {
    super(message);
  }
}

async function request<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init.headers ?? {}),
    },
  });
  if (!res.ok) {
    let body: unknown = null;
    try {
      body = await res.json();
    } catch {
      // ignore
    }
    throw new ApiError(res.status, `${res.status} ${res.statusText}`, body);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export interface BrandSummary {
  id: string;
  name: string;
  document_count: number;
  chunk_count: number;
  has_voice_profile: boolean;
}

export interface BrandDocumentInput {
  source_url?: string;
  title?: string;
  raw_text: string;
  kind?: string;
}

export interface RunSummary {
  id: string;
  brand_id: string;
  brief_text: string;
  status: "pending" | "running" | "completed" | "failed";
  started_at: string;
  finished_at: string | null;
  total_cost_usd: number;
  total_tokens: number;
  total_latency_ms: number;
  error: string | null;
}

export interface DraftRecord {
  id: string;
  channel: string;
  iteration: number;
  content: string;
  structured: Record<string, unknown> | null;
  ai_tells_score: number | null;
  brand_voice_score: number | null;
  ai_tells_findings: { flags?: Array<{ span?: string; reason?: string; severity?: string }> } | null;
  critic_notes: string | null;
  is_final: boolean;
  created_at: string;
}

export interface RunDetail extends RunSummary {
  drafts: DraftRecord[];
  nodes: NodeTrace[];
}

export interface NodeTrace {
  id: string;
  node_name: string;
  status: string;
  started_at: string;
  finished_at: string | null;
  latency_ms: number;
  error: string | null;
  llm_call_count: number;
}

export interface LlmCallRecord {
  id: string;
  node_id: string | null;
  node_name: string | null;
  provider: string;
  model: string;
  prompt_tokens: number;
  completion_tokens: number;
  cost_usd: number;
  latency_ms: number;
  attempt: number;
  fallback_from: string | null;
  error: string | null;
  started_at: string;
  prompt: unknown;
  response: unknown;
}

export interface AuditTrace {
  run: RunSummary;
  nodes: Array<NodeTrace & { llm_calls: LlmCallRecord[] }>;
}

export const api = {
  listBrands: () => request<BrandSummary[]>("/brands"),
  getBrand: (id: string) => request<BrandSummary>(`/brands/${id}`),
  createBrand: (payload: { name: string; documents: BrandDocumentInput[] }) =>
    request<BrandSummary>("/brands", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  addDocuments: (brandId: string, documents: BrandDocumentInput[]) =>
    request<BrandSummary>(`/brands/${brandId}/documents`, {
      method: "POST",
      body: JSON.stringify(documents),
    }),

  startRun: (payload: { brand_id: string; brief: string }) =>
    request<{ run_id: string }>("/runs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getRun: (id: string) => request<RunDetail>(`/runs/${id}`),
  getAudit: (id: string) => request<AuditTrace>(`/runs/${id}/audit`),
  streamUrl: (id: string) => `${BASE_URL}/runs/${id}/stream`,

  latestEval: () =>
    request<{ id: string; ran_at: string; results_md: string; summary: Record<string, unknown> } | null>(
      "/evals/latest",
    ),
};
