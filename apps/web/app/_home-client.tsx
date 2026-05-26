"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { toast } from "sonner";
import { Loader2, Plus, Sparkles, Upload } from "lucide-react";
import { api, type BrandSummary } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";

const DEFAULT_BRIEF = "Why most agencies' AI integrations fail.";

export function HomeClient() {
  const router = useRouter();
  const [brands, setBrands] = useState<BrandSummary[] | null>(null);
  const [loadingBrands, setLoadingBrands] = useState(true);

  const [selectedBrandId, setSelectedBrandId] = useState<string | null>(null);

  const [newBrandName, setNewBrandName] = useState("");
  const [newBrandText, setNewBrandText] = useState("");
  const [creating, setCreating] = useState(false);

  const [addDocsText, setAddDocsText] = useState("");
  const [addingDocs, setAddingDocs] = useState(false);

  const [brief, setBrief] = useState(DEFAULT_BRIEF);
  const [starting, setStarting] = useState(false);

  useEffect(() => {
    void refresh();
  }, []);

  async function refresh() {
    setLoadingBrands(true);
    try {
      const list = await api.listBrands();
      setBrands(list);
      if (list.length > 0 && !selectedBrandId) {
        const preferred = list.find((b) => b.name.toLowerCase() === "creatr");
        setSelectedBrandId(preferred?.id ?? list[0].id);
      }
    } catch (e) {
      toast.error(`Could not reach API: ${(e as Error).message}`);
    } finally {
      setLoadingBrands(false);
    }
  }

  function splitIntoDocs(blob: string): { raw_text: string; title?: string }[] {
    const sections = blob
      .split(/^\s*-{3,}\s*$/m)
      .map((s) => s.trim())
      .filter((s) => s.length > 20);
    if (sections.length === 0) {
      const trimmed = blob.trim();
      return trimmed.length > 0 ? [{ raw_text: trimmed }] : [];
    }
    return sections.map((section) => {
      const lines = section.split("\n");
      const firstNonEmpty = lines.findIndex((l) => l.trim().length > 0);
      if (firstNonEmpty >= 0 && /^#+\s+/.test(lines[firstNonEmpty].trim())) {
        const title = lines[firstNonEmpty].trim().replace(/^#+\s*/, "");
        const rest = lines.slice(firstNonEmpty + 1).join("\n").trim();
        if (rest.length > 0) return { raw_text: rest, title };
      }
      return { raw_text: section };
    });
  }

  async function createBrand() {
    if (!newBrandName.trim() || !newBrandText.trim()) {
      toast.warning("Brand name and at least one document required.");
      return;
    }
    setCreating(true);
    try {
      const docs = splitIntoDocs(newBrandText);
      const brand = await api.createBrand({ name: newBrandName.trim(), documents: docs });
      toast.success(`Ingested ${brand.chunk_count} chunks for ${brand.name}.`);
      setNewBrandName("");
      setNewBrandText("");
      await refresh();
      setSelectedBrandId(brand.id);
    } catch (e) {
      toast.error(`Ingest failed: ${(e as Error).message}`);
    } finally {
      setCreating(false);
    }
  }

  async function addDocsToSelected() {
    if (!selectedBrandId) {
      toast.warning("Pick a brand first.");
      return;
    }
    if (!addDocsText.trim()) {
      toast.warning("Paste at least one document.");
      return;
    }
    setAddingDocs(true);
    try {
      const docs = splitIntoDocs(addDocsText);
      const brand = await api.addDocuments(selectedBrandId, docs);
      toast.success(
        `Added ${docs.length} doc${docs.length === 1 ? "" : "s"} to ${brand.name}. Now ${brand.chunk_count} chunks.`,
      );
      setAddDocsText("");
      await refresh();
    } catch (e) {
      toast.error(`Add failed: ${(e as Error).message}`);
    } finally {
      setAddingDocs(false);
    }
  }

  async function startRun() {
    if (!selectedBrandId) {
      toast.warning("Pick or create a brand first.");
      return;
    }
    if (brief.trim().length < 10) {
      toast.warning("Brief is too short.");
      return;
    }
    setStarting(true);
    try {
      const { run_id } = await api.startRun({ brand_id: selectedBrandId, brief: brief.trim() });
      router.push(`/run/${run_id}`);
    } catch (e) {
      toast.error(`Could not start run: ${(e as Error).message}`);
      setStarting(false);
    }
  }

  return (
    <div className="grid gap-8 lg:grid-cols-[1fr,1.2fr]">
      <Card>
        <CardHeader>
          <CardTitle>1. Brand corpus</CardTitle>
          <CardDescription>
            Pick an existing brand or paste samples (separate documents with a blank line).
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-6">
          {loadingBrands ? (
            <div className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="size-4 animate-spin" /> loading brands…
            </div>
          ) : brands && brands.length > 0 ? (
            <div className="space-y-2">
              <div className="text-xs uppercase tracking-wider text-muted-foreground">
                existing brands
              </div>
              <div className="flex flex-wrap gap-2">
                {brands.map((b) => (
                  <button
                    key={b.id}
                    onClick={() => setSelectedBrandId(b.id)}
                    className={`rounded-md border px-3 py-2 text-left transition-colors ${
                      selectedBrandId === b.id
                        ? "border-foreground bg-secondary"
                        : "border-border hover:bg-accent"
                    }`}
                  >
                    <div className="font-medium text-sm">{b.name}</div>
                    <div className="text-xs text-muted-foreground">
                      {b.document_count} docs · {b.chunk_count} chunks
                      {b.has_voice_profile ? " · voice profile" : ""}
                    </div>
                  </button>
                ))}
              </div>
            </div>
          ) : (
            <div className="text-sm text-muted-foreground">No brands yet. Create one below.</div>
          )}

          {selectedBrandId && brands && (
            <>
              <Separator />
              <div className="space-y-3">
                <div className="text-xs uppercase tracking-wider text-muted-foreground">
                  add documents to{" "}
                  <span className="font-medium text-foreground">
                    {brands.find((b) => b.id === selectedBrandId)?.name}
                  </span>
                </div>
                <Textarea
                  placeholder={
                    "Paste one or more new documents.\n\n# Optional title for first doc\nDocument body...\n\n---\n\n# Optional title for second doc\nMore content...\n\nSeparator: a line with --- between docs.\nVoice profile is recomputed over the full corpus."
                  }
                  rows={8}
                  value={addDocsText}
                  onChange={(e) => setAddDocsText(e.target.value)}
                />
                <Button
                  onClick={addDocsToSelected}
                  disabled={addingDocs || !addDocsText.trim()}
                  variant="secondary"
                  className="w-full"
                >
                  {addingDocs ? (
                    <Loader2 className="size-4 animate-spin" />
                  ) : (
                    <Plus className="size-4" />
                  )}
                  Add documents
                </Button>
              </div>
            </>
          )}

          <Separator />

          <div className="space-y-3">
            <div className="text-xs uppercase tracking-wider text-muted-foreground">
              create new brand
            </div>
            <Input
              placeholder="Brand name (e.g., creatr)"
              value={newBrandName}
              onChange={(e) => setNewBrandName(e.target.value)}
            />
            <Textarea
              placeholder={
                "Paste 3-10 samples of the brand's existing content.\n\n# Optional title\nDocument body goes here...\n\n---\n\n# Another doc\nMore content...\n\nSeparator: a line with --- between docs."
              }
              rows={8}
              value={newBrandText}
              onChange={(e) => setNewBrandText(e.target.value)}
            />
            <Button
              onClick={createBrand}
              disabled={creating || !newBrandName.trim() || !newBrandText.trim()}
              className="w-full"
            >
              {creating ? (
                <Loader2 className="size-4 animate-spin" />
              ) : (
                <Upload className="size-4" />
              )}
              Ingest brand
            </Button>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>2. Brief</CardTitle>
          <CardDescription>
            One opinionated topic. The agent plans, drafts, scores, and rewrites until both
            scores pass thresholds.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          {selectedBrandId && brands ? (
            <div className="text-sm">
              Generating for{" "}
              <Badge variant="secondary">
                {brands.find((b) => b.id === selectedBrandId)?.name ?? "—"}
              </Badge>
            </div>
          ) : (
            <div className="text-sm text-muted-foreground">No brand selected.</div>
          )}

          <Textarea
            rows={6}
            value={brief}
            onChange={(e) => setBrief(e.target.value)}
            placeholder="Why most agencies' AI integrations fail."
          />

          <div className="flex flex-wrap gap-2 text-xs text-muted-foreground">
            <span>Channels:</span>
            <Badge variant="outline">LinkedIn post</Badge>
            <Badge variant="outline">Short-form Reel</Badge>
          </div>

          <div className="rounded-md border border-dashed border-border bg-secondary/40 p-3 text-xs text-muted-foreground">
            What runs:
            <ol className="mt-1 list-decimal pl-5 space-y-0.5">
              <li>brief_parser → structured spec</li>
              <li>retrieve → hybrid (dense + BM25 + RRF)</li>
              <li>channel_planner → linkedin & reel outlines</li>
              <li>linkedin_writer + reel_writer (parallel)</li>
              <li>ai_tells + brand_voice scorers</li>
              <li>rewriter loop (≤3) until both thresholds pass</li>
              <li>finalize → totals + audit</li>
            </ol>
          </div>

          <Button
            onClick={startRun}
            disabled={starting || !selectedBrandId}
            className="w-full"
            size="lg"
          >
            {starting ? (
              <Loader2 className="size-4 animate-spin" />
            ) : (
              <Sparkles className="size-4" />
            )}
            Run agent
          </Button>
        </CardContent>
      </Card>
    </div>
  );
}
