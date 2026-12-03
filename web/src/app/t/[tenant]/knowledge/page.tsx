"use client";

import { useCallback, useEffect, useState } from "react";
import { useConsole } from "@/components/console-context";
import {
  Badge,
  Button,
  Card,
  ErrorNote,
  Eyebrow,
  PageHeader,
  cx,
} from "@/components/ui";
import {
  api,
  type IngestReport,
  type KnowledgeOverview,
  type KnowledgeSearch,
} from "@/lib/api";

const EXAMPLES = [
  "Do you only work with monday.com?",
  "How long does a setup take?",
  "Can you move us off spreadsheets?",
  "Do you work outside Australia?",
];

export default function KnowledgePage() {
  const { tenant, me, debug } = useConsole();
  const base = `/tenants/${tenant.tenant_id}/knowledge`;
  const [overview, setOverview] = useState<KnowledgeOverview | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ingesting, setIngesting] = useState(false);
  const [report, setReport] = useState<IngestReport | null>(null);
  const [query, setQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [result, setResult] = useState<KnowledgeSearch | null>(null);

  const load = useCallback(() => {
    api<KnowledgeOverview>(base)
      .then(setOverview)
      .catch((e: Error) => setError(e.message));
  }, [base]);

  useEffect(() => {
    let cancelled = false;
    api<KnowledgeOverview>(base)
      .then((o) => {
        if (!cancelled) setOverview(o);
      })
      .catch((e: Error) => {
        if (!cancelled) setError(e.message);
      });
    return () => {
      cancelled = true;
    };
  }, [base]);

  async function ingest() {
    setIngesting(true);
    setError(null);
    try {
      setReport(await api<IngestReport>(`${base}/ingest`, { method: "POST" }));
      load();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setIngesting(false);
    }
  }

  async function search(q: string) {
    const text = q.trim();
    if (!text) return;
    setQuery(text);
    setSearching(true);
    setError(null);
    try {
      setResult(
        await api<KnowledgeSearch>(
          `${base}/search?q=${encodeURIComponent(text)}`,
        ),
      );
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSearching(false);
    }
  }

  if (!overview)
    return error ? (
      <ErrorNote message={error} />
    ) : (
      <p className="text-muted">Loading…</p>
    );
  const isAdmin = me.role === "admin";
  const placeholders = overview.documents.filter(
    (d) => d.is_placeholder,
  ).length;

  return (
    <>
      <PageHeader
        eyebrow={`Knowledge base · ${overview.pack_id}`}
        title="What the agent can look up"
        meta={
          overview.mode === "vector"
            ? `Meaning-based search · ${overview.embedding_model}`
            : `Keyword search · vector search is off${overview.mode_reason ? ` (${overview.mode_reason})` : ""}`
        }
        actions={
          isAdmin && (
            <Button onClick={ingest} disabled={ingesting}>
              {ingesting ? "Loading…" : "Load pack documents"}
            </Button>
          )
        }
      />

      {error && <ErrorNote message={error} />}

      {placeholders > 0 && (
        <div className="mb-4 rounded-lg bg-external-soft px-4 py-3 text-sm text-external">
          {placeholders} of {overview.documents.length} documents are FAKE
          placeholders. They are used on test calls only and must be replaced
          with Fruition&apos;s real material.
        </div>
      )}

      {report && (
        <Card className="mb-4">
          <Eyebrow>Last load</Eyebrow>
          <p className="mt-2 text-sm">
            {report.documents} updated · {report.unchanged} unchanged ·{" "}
            {report.removed} removed · {report.chunks} passages
            {report.mode === "vector" &&
              ` · ${report.embedded_chunks} embedded`}
          </p>
          {report.warning && (
            <p className="mt-1 text-xs text-external">{report.warning}</p>
          )}
        </Card>
      )}

      <div className="grid gap-3 lg:grid-cols-[1fr_1.4fr]">
        <div>
          <Eyebrow>Documents</Eyebrow>
          {overview.documents.length === 0 ? (
            <Card className="mt-3">
              <p className="text-sm text-muted">
                Nothing loaded yet.{" "}
                {isAdmin
                  ? "Press “Load pack documents” to read the pack's knowledge folder."
                  : "Ask an admin to load the pack documents."}
              </p>
            </Card>
          ) : (
            <div className="mt-3 flex flex-col gap-2">
              {overview.documents.map((d) => (
                <Card key={d.uri} className="py-4">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">{d.title}</span>
                    <div className="flex gap-1">
                      {d.is_placeholder && <Badge tone="external">FAKE</Badge>}
                      <Badge>{d.chunk_count} passages</Badge>
                    </div>
                  </div>
                  <p className="mt-1 text-xs text-muted">
                    {d.kind.replaceAll("_", " ")} ·{" "}
                    {d.embedding_model
                      ? `embedded (${d.embedding_model})`
                      : "keyword only"}
                    {debug && (
                      <span className="ml-2 font-mono text-faint">{d.uri}</span>
                    )}
                  </p>
                </Card>
              ))}
            </div>
          )}
          {overview.config && (
            <p className="mt-3 text-xs text-muted">
              On a call: top {overview.config.top_k} passages, minimum score{" "}
              {overview.config.min_score}, within{" "}
              {overview.config.retrieval_budget_ms} ms. Used only for open
              questions without an approved answer; never read out word for
              word.
            </p>
          )}
        </div>

        <div>
          <Eyebrow>Try a question a prospect might ask</Eyebrow>
          <form
            className="mt-3 flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              void search(query);
            }}
          >
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g. How long does a setup take?"
              className="flex-1 rounded-lg bg-surface px-3 py-2 text-sm text-ink outline-none"
            />
            <Button type="submit" disabled={searching || !query.trim()}>
              {searching ? "Searching…" : "Search"}
            </Button>
          </form>
          <div className="mt-2 flex flex-wrap gap-2">
            {EXAMPLES.map((ex) => (
              <button
                key={ex}
                onClick={() => void search(ex)}
                className="rounded-md bg-surface-2 px-2 py-1 text-xs text-muted hover:text-ink"
              >
                {ex}
              </button>
            ))}
          </div>

          {result && (
            <div className="mt-4 flex flex-col gap-2">
              <p className="text-xs text-muted">
                {result.hits.length} result{result.hits.length === 1 ? "" : "s"}{" "}
                · {result.mode === "vector" ? "meaning-based" : "keyword"}{" "}
                search
                {result.min_score !== null &&
                  ` · minimum score ${result.min_score}`}
              </p>
              {result.warning && (
                <p className="text-xs text-external">{result.warning}</p>
              )}
              {result.hits.length === 0 && (
                <Card>
                  <p className="text-sm text-muted">
                    No passage is close enough. On a call the agent would say{" "}
                    {tenant.tenant_id === "fruition" ? "Nikhil" : "a colleague"}{" "}
                    can cover it.
                  </p>
                </Card>
              )}
              {result.hits.map((h, i) => (
                <Card
                  key={h.chunk_id}
                  className={cx(i === 0 && "ring-1 ring-accent")}
                >
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold">
                      {h.document_title}
                    </span>
                    <Badge tone={i === 0 ? "accent" : "neutral"}>
                      score {h.score.toFixed(2)}
                    </Badge>
                  </div>
                  <p className="mt-2 whitespace-pre-line text-sm text-muted">
                    {h.text}
                  </p>
                </Card>
              ))}
            </div>
          )}
        </div>
      </div>
    </>
  );
}
