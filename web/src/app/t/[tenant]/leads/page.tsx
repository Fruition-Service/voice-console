"use client";

import { type DragEvent, useCallback, useEffect, useRef, useState } from "react";
import { useConsole } from "@/components/console-context";
import { Badge, Button, Card, ErrorNote, PageHeader, Stat, cx } from "@/components/ui";
import {
  api,
  type ImportReport,
  type ImportSummary,
  type Lead,
  type LeadList,
} from "@/lib/api";
import { fmtDateTime, reasonLabel } from "@/lib/labels";

const FILTERS = ["all", "ready", "rejected", "called", "done"] as const;
type Filter = (typeof FILTERS)[number];

const STATUS_TONE = {
  ready: "delivery",
  rejected: "danger",
  called: "accent",
  done: "neutral",
} as const;

function fetchLeads(base: string, filter: Filter) {
  const q = filter === "all" ? "" : `?status=${filter}`;
  return Promise.all([
    api<LeadList>(`${base}${q}`),
    api<ImportSummary[]>(`${base}/imports`),
  ]);
}

export default function LeadsPage() {
  const { tenant, debug } = useConsole();
  const base = `/tenants/${tenant.tenant_id}/leads`;
  const [tab, setTab] = useState<"leads" | "imports">("leads");
  const [filter, setFilter] = useState<Filter>("all");
  const [list, setList] = useState<LeadList | null>(null);
  const [imports, setImports] = useState<ImportSummary[]>([]);
  const [report, setReport] = useState<ImportReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    const [l, i] = await fetchLeads(base, filter);
    setList(l);
    setImports(i);
  }, [base, filter]);

  useEffect(() => {
    let cancelled = false;
    fetchLeads(base, filter)
      .then(([l, i]) => {
        if (cancelled) return;
        setList(l);
        setImports(i);
      })
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [base, filter]);

  async function upload(file: File) {
    setUploading(true);
    setError(null);
    try {
      const body = new FormData();
      body.append("file", file);
      const r = await api<ImportReport>(`${base}/import`, { method: "POST", body });
      setReport(r);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Upload failed");
    } finally {
      setUploading(false);
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    const file = e.dataTransfer.files[0];
    if (file) void upload(file);
  }

  const counts = list?.counts ?? {};
  const total = Object.values(counts).reduce((a, b) => a + b, 0);

  return (
    <>
      <PageHeader
        eyebrow="Lead sources"
        title="Leads and"
        accent="pre-qualification"
        meta="Every upload is screened before any lead can be called. Rejected leads are kept with a reason."
      />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat value={total} label="Leads stored" />
        <Stat value={counts.ready ?? 0} label="Ready to call" tone="delivery" />
        <Stat value={counts.rejected ?? 0} label="Rejected at import" tone="danger" />
        <Stat value={(counts.called ?? 0) + (counts.done ?? 0)} label="Called" tone="accent" />
      </div>

      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={cx(
          "mt-6 flex flex-wrap items-center justify-between gap-4 rounded-xl border border-dashed px-6 py-6 transition",
          dragging ? "border-accent-ink bg-accent-soft" : "border-edge bg-surface",
        )}
      >
        <div>
          <p className="font-semibold">Drop a .csv or .xlsx lead file here</p>
          <p className="mt-1 text-sm text-muted">
            Columns are mapped per client. Pack:{" "}
            <span className="font-mono text-ink">{tenant.packs[0]}</span>
          </p>
        </div>
        <input
          ref={fileInput}
          type="file"
          accept=".csv,.xlsx"
          className="hidden"
          onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])}
        />
        <Button onClick={() => fileInput.current?.click()} disabled={uploading}>
          {uploading ? "Screening…" : "Choose file"}
        </Button>
      </div>

      {error && (
        <div className="mt-4">
          <ErrorNote message={error} />
        </div>
      )}
      {report && <ReportCard report={report} debug={debug} onClose={() => setReport(null)} />}

      <div className="mt-10 flex items-center gap-6">
        {(["leads", "imports"] as const).map((t) => (
          <button
            key={t}
            onClick={() => setTab(t)}
            className={cx(
              "pb-1 text-sm",
              tab === t ? "font-semibold text-ink" : "text-muted hover:text-ink",
            )}
          >
            {t === "leads" ? "Leads" : "Import history"}
            {tab === t && <span className="mt-1 block h-0.5 rounded bg-accent-ink" />}
          </button>
        ))}
        <span className="text-sm text-faint">Do-not-call list · coming</span>
      </div>

      {tab === "leads" ? (
        <>
          <div className="mt-4 flex gap-2">
            {FILTERS.map((f) => (
              <button
                key={f}
                onClick={() => setFilter(f)}
                className={cx(
                  "rounded-full px-3 py-1 text-xs capitalize",
                  filter === f ? "bg-accent text-white" : "bg-surface text-muted hover:text-ink",
                )}
              >
                {f}
                {f !== "all" && counts[f] !== undefined && (
                  <span className="ml-1 opacity-70">{counts[f]}</span>
                )}
              </button>
            ))}
          </div>
          <LeadTable leads={list?.leads ?? []} debug={debug} />
        </>
      ) : (
        <ImportTable imports={imports} debug={debug} />
      )}
    </>
  );
}

function ReportCard({
  report,
  debug,
  onClose,
}: {
  report: ImportReport;
  debug: boolean;
  onClose: () => void;
}) {
  const reasons = Object.entries(report.rejected_by_reason).sort((a, b) => b[1] - a[1]);
  return (
    <Card className="mt-4">
      <div className="flex items-start justify-between">
        <div>
          <p className="text-[11px] uppercase tracking-[0.14em] text-muted">Import report</p>
          <p className="mt-1 font-semibold">
            {report.source.replace("upload:", "")} · {report.total} rows ·{" "}
            <span className="text-delivery">{report.ready} ready</span> ·{" "}
            <span className="text-danger">{report.rejected} rejected</span>
          </p>
          {debug && <p className="mt-1 font-mono text-xs text-faint">{report.import_id}</p>}
        </div>
        <button onClick={onClose} className="text-sm text-muted hover:text-ink">
          Close
        </button>
      </div>
      {reasons.length > 0 && (
        <div className="mt-4 flex flex-wrap gap-2">
          {reasons.map(([code, n]) => (
            <Badge key={code} tone="danger">
              {reasonLabel(code, debug)} · {n}
            </Badge>
          ))}
        </div>
      )}
      {report.checks.length > 0 && (
        <table className="mt-4 w-full text-sm">
          <thead className="text-left text-xs text-muted">
            <tr>
              <th className="py-2 font-normal">Row</th>
              <th className="py-2 font-normal">Lead ID</th>
              <th className="py-2 font-normal">Why rejected</th>
            </tr>
          </thead>
          <tbody>
            {report.checks.map((c) => (
              <tr key={`${c.row_number}-${c.external_id}`} className="odd:bg-surface-2">
                <td className="px-2 py-1.5 font-mono text-muted">{c.row_number}</td>
                <td className="px-2 py-1.5 font-mono">{c.external_id ?? "—"}</td>
                <td className="px-2 py-1.5">
                  {c.reason_codes.map((r) => reasonLabel(r, debug)).join(", ")}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );
}

function LeadTable({ leads, debug }: { leads: Lead[]; debug: boolean }) {
  if (leads.length === 0) {
    return <p className="mt-6 text-sm text-muted">No leads yet. Upload a file to start.</p>;
  }
  return (
    <div className="mt-4 overflow-x-auto rounded-xl bg-surface">
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-muted">
          <tr>
            {["ID", "Name", "Phone", "State", "Timezone", "Debt", "Status", "Why"].map((h) => (
              <th key={h} className="px-4 py-3 font-normal">
                {h}
              </th>
            ))}
            {debug && <th className="px-4 py-3 font-normal">Updated</th>}
          </tr>
        </thead>
        <tbody>
          {leads.map((l, i) => (
            <tr key={`${l.external_id}-${i}`} className="odd:bg-surface-2">
              <td className="px-4 py-2 font-mono text-muted">{l.external_id ?? "—"}</td>
              <td className="px-4 py-2">
                {[l.first_name, l.last_name].filter(Boolean).join(" ") || "—"}
              </td>
              <td className="px-4 py-2 font-mono">{l.phone_e164 ?? "—"}</td>
              <td className="px-4 py-2">{l.state ?? "—"}</td>
              <td className="px-4 py-2 text-muted">{l.timezone?.split("/").pop() ?? "—"}</td>
              <td className="px-4 py-2 tabular-nums">{l.attributes.listed_debt ?? "—"}</td>
              <td className="px-4 py-2">
                <Badge tone={STATUS_TONE[l.status]}>{l.status}</Badge>
              </td>
              <td className="px-4 py-2 text-muted">
                {l.reason_codes.map((r) => reasonLabel(r, debug)).join(", ") || "·"}
              </td>
              {debug && (
                <td className="px-4 py-2 text-xs text-faint">{fmtDateTime(l.updated_at)}</td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ImportTable({ imports, debug }: { imports: ImportSummary[]; debug: boolean }) {
  if (imports.length === 0) return <p className="mt-6 text-sm text-muted">No imports yet.</p>;
  return (
    <div className="mt-4 overflow-x-auto rounded-xl bg-surface">
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-muted">
          <tr>
            {["When", "Source", "Rows", "Ready", "Rejected", "Top reasons"].map((h) => (
              <th key={h} className="px-4 py-3 font-normal">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {imports.map((imp) => (
            <tr key={imp.import_id} className="odd:bg-surface-2">
              <td className="px-4 py-2 text-muted">{fmtDateTime(imp.created_at)}</td>
              <td className="px-4 py-2">
                {imp.source.replace("upload:", "")}
                {debug && (
                  <span className="ml-2 font-mono text-xs text-faint">{imp.import_id}</span>
                )}
              </td>
              <td className="px-4 py-2 tabular-nums">{imp.total}</td>
              <td className="px-4 py-2 tabular-nums text-delivery">{imp.ready}</td>
              <td className="px-4 py-2 tabular-nums text-danger">{imp.rejected}</td>
              <td className="px-4 py-2 text-muted">
                {Object.entries(imp.rejected_by_reason)
                  .sort((a, b) => b[1] - a[1])
                  .slice(0, 3)
                  .map(([c, n]) => `${reasonLabel(c, debug)} ${n}`)
                  .join(" · ")}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
