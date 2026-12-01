"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useConsole } from "@/components/console-context";
import { Badge, Button, Card, ErrorNote, Eyebrow, PageHeader, cx } from "@/components/ui";
import {
  api,
  type CallState,
  type FlowConfigUpdate,
  type FlowConfigView,
  type Lead,
  type LeadList,
  type QualificationEvent,
  type Rule,
  type WorkbenchState,
} from "@/lib/api";
import { reasonLabel, slotLabel } from "@/lib/labels";

type Tab = "pool" | "runner" | "rules";
type Filter = "all" | "ready" | "rejected" | "called" | "done";

const FILTERS: Filter[] = ["all", "ready", "rejected", "called", "done"];
const SLOT_TYPES = ["bool", "int_usd", "int", "enum", "text"] as const;
const RULE_OPS = ["is_true", "gte", "lte", "eq", "in"] as const;

const STATUS_TONE: Record<string, "neutral" | "accent" | "delivery" | "danger" | "external"> = {
  ready: "delivery",
  rejected: "danger",
  called: "accent",
  done: "neutral",
};

function parseRuleInput(op: string, raw: string): number | boolean | string | string[] | null {
  if (op === "is_true") return null;
  if (op === "gte" || op === "lte") {
    const n = Number(raw);
    return Number.isFinite(n) ? Math.round(n) : 0;
  }
  if (op === "in") {
    return raw
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);
  }
  return raw;
}

function formatRuleValue(r: Rule): string {
  if (r.op === "is_true" || r.value === null) return "";
  if (Array.isArray(r.value)) return r.value.join(", ");
  return String(r.value);
}

export default function QualificationPage() {
  const { tenant, me, debug } = useConsole();
  const isAdmin = me.role === "admin";
  const packId = tenant.packs[0];
  const base = `/tenants/${tenant.tenant_id}/qualification`;

  const [tab, setTab] = useState<Tab>("pool");
  const [flowCfg, setFlowCfg] = useState<FlowConfigView | null>(null);
  const [draft, setDraft] = useState<FlowConfigUpdate | null>(null);
  const [leads, setLeads] = useState<Lead[]>([]);
  const [counts, setCounts] = useState<Record<string, number>>({});
  const [filter, setFilter] = useState<Filter>("all");
  const [search, setSearch] = useState("");
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());
  const [poolSummary, setPoolSummary] = useState<Record<string, unknown> | null>(null);

  const [activeLeadId, setActiveLeadId] = useState("");
  const [wbState, setWbState] = useState<CallState | null>(null);
  const [stepInput, setStepInput] = useState("");
  const [lastDecision, setLastDecision] = useState<Record<string, unknown> | null>(null);

  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const activeLeadRef = useRef(activeLeadId);
  useEffect(() => {
    activeLeadRef.current = activeLeadId;
  }, [activeLeadId]);

  const refreshData = useCallback(async () => {
    const [cfg, leadRes] = await Promise.all([
      api<FlowConfigView>(`${base}/flows/${packId}`),
      api<LeadList>(`/tenants/${tenant.tenant_id}/leads?limit=500`),
    ]);
    setFlowCfg(cfg);
    setDraft({
      name: cfg.name,
      flow: cfg.flow,
      rules: cfg.rules,
      lead_rules: cfg.lead_rules,
      computed: cfg.computed,
      is_active: cfg.is_active,
    });
    const valid = leadRes.leads.filter((l) => Boolean(l.external_id));
    setLeads(valid);
    setCounts(leadRes.counts);
    setActiveLeadId((prev) => {
      if (prev && valid.some((l) => l.external_id === prev)) return prev;
      return valid.find((l) => l.status === "ready")?.external_id ?? valid[0]?.external_id ?? "";
    });
  }, [base, packId, tenant.tenant_id]);

  const refreshWorkbench = useCallback(
    async (leadId: string) => {
      if (!leadId) {
        setWbState(null);
        return;
      }
      const res = await api<WorkbenchState>(`${base}/workbench/${encodeURIComponent(leadId)}`);
      setWbState(res.state);
    },
    [base],
  );

  // Initial load
  useEffect(() => {
    let cancelled = false;
    Promise.all([
      api<FlowConfigView>(`${base}/flows/${packId}`),
      api<LeadList>(`/tenants/${tenant.tenant_id}/leads?limit=500`),
    ])
      .then(([cfg, leadRes]) => {
        if (cancelled) return;
        setFlowCfg(cfg);
        setDraft({
          name: cfg.name,
          flow: cfg.flow,
          rules: cfg.rules,
          lead_rules: cfg.lead_rules,
          computed: cfg.computed,
          is_active: cfg.is_active,
        });
        const valid = leadRes.leads.filter((l) => Boolean(l.external_id));
        setLeads(valid);
        setCounts(leadRes.counts);
        setActiveLeadId(
          valid.find((l) => l.status === "ready")?.external_id ?? valid[0]?.external_id ?? "",
        );
      })
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [base, packId, tenant.tenant_id]);

  // Load workbench when activeLeadId changes
  useEffect(() => {
    if (!activeLeadId) return;
    let cancelled = false;
    api<WorkbenchState>(`${base}/workbench/${encodeURIComponent(activeLeadId)}`)
      .then((res) => {
        if (cancelled) return;
        setWbState(res.state);
        setStepInput("");
        setLastDecision(null);
      })
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [base, activeLeadId]);

  // Single stable SSE connection tailing live worker events only (after=$)
  useEffect(() => {
    const es = new EventSource(`/api${base}/events?after=$`);
    es.addEventListener("qualification", (e) => {
      const evt = JSON.parse((e as MessageEvent<string>).data) as QualificationEvent;
      if (evt.status === "failed") {
        setError(String(evt.result.error ?? `Worker job ${evt.action} failed`));
        setBusy(false);
        return;
      }
      if (evt.status !== "done") return;

      setBusy(false);
      if (evt.action === "qualify_pool" || evt.action === "re_screen_batch" || evt.action === "seed_pool") {
        setPoolSummary(evt.result);
      }
      if (evt.action === "step_answer" && evt.result.state) {
        setWbState(evt.result.state as CallState);
        setLastDecision((evt.result.response as Record<string, unknown>) ?? null);
        setStepInput("");
      } else if (evt.lead_id && evt.lead_id === activeLeadRef.current) {
        void refreshWorkbench(evt.lead_id);
      }
      void refreshData();
    });
    return () => {
      es.close();
    };
  }, [base, refreshData, refreshWorkbench]);

  async function runAction(
    action: string,
    payload: Record<string, unknown> = {},
    leadId: string | null = null,
  ) {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api<{ run_id: string; status: string; result?: Record<string, unknown> }>(
        `${base}/actions`,
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ pack_id: packId, lead_id: leadId, action, payload }),
        },
      );
      if (res.status === "done") {
        setBusy(false);
        if (res.result) setPoolSummary(res.result);
        await refreshData();
        if (leadId) await refreshWorkbench(leadId);
      } else {
        // Fallback sync after worker executes in case SSE reconnects
        setTimeout(() => {
          void refreshData();
          if (leadId) void refreshWorkbench(leadId);
          setBusy(false);
        }, 700);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Action failed");
      setBusy(false);
    }
  }

  async function saveRules() {
    if (!draft) return;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const saved = await api<FlowConfigView>(`${base}/flows/${packId}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(draft),
      });
      setFlowCfg(saved);
      setNotice(saved.is_active ? "Rules saved & active." : "Draft saved (inactive).");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  async function resetRules() {
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      const reset = await api<FlowConfigView>(`${base}/flows/${packId}/reset`, { method: "POST" });
      setFlowCfg(reset);
      setDraft({
        name: reset.name,
        flow: reset.flow,
        rules: reset.rules,
        lead_rules: reset.lead_rules,
        computed: reset.computed,
        is_active: reset.is_active,
      });
      setNotice("Reverted to YAML baseline.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Reset failed");
    } finally {
      setSaving(false);
    }
  }

  const visibleLeads = useMemo(() => {
    const q = search.trim().toLowerCase();
    return leads.filter((l) => {
      if (filter !== "all" && l.status !== filter) return false;
      if (!q) return true;
      const hay = `${l.external_id ?? ""} ${l.first_name ?? ""} ${l.last_name ?? ""} ${l.state ?? ""}`.toLowerCase();
      return hay.includes(q);
    });
  }, [leads, filter, search]);

  function selectCount(n: number) {
    const next = new Set<string>();
    for (const l of visibleLeads.slice(0, n)) {
      if (l.external_id) next.add(l.external_id);
    }
    setSelectedIds(next);
  }

  function toggleOne(id: string) {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  if (!flowCfg || !draft) {
    return error ? <ErrorNote message={error} /> : <p className="text-muted">Loading…</p>;
  }

  const activeLead = leads.find((l) => l.external_id === activeLeadId) ?? null;
  const ruleBySlot = new Map(flowCfg.rules.map((r) => [r.slot, r]));
  const currentStepId = wbState?.state ?? flowCfg.flow[0]?.id;
  const currentStep = flowCfg.flow.find((s) => s.id === currentStepId) ?? flowCfg.flow[0];
  const currentRule = currentStep?.slot ? ruleBySlot.get(currentStep.slot) : undefined;
  const totalLeads = Object.values(counts).reduce((a, b) => a + b, 0);

  return (
    <>
      <PageHeader
        eyebrow="Lead qualification"
        title="Pool &"
        accent="rule runner"
        meta={`${totalLeads} leads · ${counts.ready ?? 0} ready · ${counts.rejected ?? 0} rejected · rules: ${flowCfg.source === "db" && flowCfg.is_active ? "custom active" : "YAML baseline"}`}
        actions={
          <Button
            variant="ghost"
            disabled={busy}
            onClick={() => void runAction("seed_pool", {}, null)}
          >
            {busy ? "Working…" : "Load 50-lead pool"}
          </Button>
        }
      />

      {error && (
        <div className="mb-4">
          <ErrorNote message={error} />
        </div>
      )}
      {notice && (
        <div className="mb-4 rounded-lg bg-delivery-soft px-4 py-3 text-sm text-delivery">
          {notice}
        </div>
      )}

      {/* Clean 3-tab navigation */}
      <div className="flex items-center gap-6 border-b border-edge pb-2">
        {(
          [
            ["pool", `1. Lead Pool (${visibleLeads.length})`],
            ["runner", "2. Step Runner"],
            ["rules", "3. Rules & Steps"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={cx(
              "pb-1 text-sm transition",
              tab === key ? "font-semibold text-accent-ink" : "text-muted hover:text-ink",
            )}
          >
            {label}
          </button>
        ))}
      </div>

      {/* TAB 1: LEAD POOL */}
      {tab === "pool" && (
        <div className="mt-6 flex flex-col gap-4">
          <Card className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-muted">Quick select:</span>
              {[5, 10, 25].map((n) => (
                <Button key={n} variant="ghost" onClick={() => selectCount(n)}>
                  {n}
                </Button>
              ))}
              <Button variant="ghost" onClick={() => selectCount(visibleLeads.length)}>
                All ({visibleLeads.length})
              </Button>
              {selectedIds.size > 0 && (
                <Button variant="ghost" onClick={() => setSelectedIds(new Set())}>
                  Clear
                </Button>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                disabled={busy || selectedIds.size === 0}
                onClick={() =>
                  void runAction("qualify_pool", { lead_ids: Array.from(selectedIds) }, null)
                }
              >
                {busy ? "Qualifying…" : `Qualify selected (${selectedIds.size})`}
              </Button>
              <Button
                variant="ghost"
                disabled={busy || selectedIds.size === 0}
                onClick={() =>
                  void runAction("reset_ready", { lead_ids: Array.from(selectedIds) }, null)
                }
              >
                Reset selected
              </Button>
            </div>
          </Card>

          {poolSummary && typeof poolSummary.screened === "number" && (
            <Card className="flex flex-wrap items-center gap-4 bg-surface-2 text-sm">
              <Eyebrow>Pool Result</Eyebrow>
              <span>
                Screened <strong className="text-ink">{String(poolSummary.screened)}</strong>
              </span>
              <Badge tone="delivery">{String(poolSummary.ready ?? 0)} qualified</Badge>
              <Badge tone="danger">{String(poolSummary.rejected ?? 0)} rejected</Badge>
              {typeof poolSummary.rejected_by_reason === "object" &&
                poolSummary.rejected_by_reason !== null &&
                Object.entries(poolSummary.rejected_by_reason as Record<string, number>).map(
                  ([code, n]) => (
                    <span key={code} className="text-xs text-muted">
                      {reasonLabel(code, debug)}: {n}
                    </span>
                  ),
                )}
            </Card>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-1.5">
              {FILTERS.map((f) => (
                <button
                  key={f}
                  onClick={() => setFilter(f)}
                  className={cx(
                    "rounded-lg px-3 py-1.5 text-xs capitalize transition",
                    filter === f
                      ? "bg-accent-soft font-semibold text-accent-ink"
                      : "bg-surface text-muted hover:text-ink",
                  )}
                >
                  {f} {f !== "all" ? `(${counts[f] ?? 0})` : `(${totalLeads})`}
                </button>
              ))}
            </div>
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search ID, name, or state…"
              className="w-60 rounded-lg bg-surface px-3 py-1.5 text-sm text-ink outline-none focus:ring-2 focus:ring-accent"
            />
          </div>

          <div className="overflow-x-auto rounded-xl bg-surface">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-edge text-xs text-muted">
                <tr>
                  <th className="px-4 py-3">
                    <input
                      type="checkbox"
                      checked={
                        visibleLeads.length > 0 &&
                        visibleLeads.every((l) => l.external_id && selectedIds.has(l.external_id))
                      }
                      onChange={(e) =>
                        e.target.checked ? selectCount(visibleLeads.length) : setSelectedIds(new Set())
                      }
                      aria-label="Select all visible"
                    />
                  </th>
                  <th className="px-3 py-3">ID</th>
                  <th className="px-3 py-3">Lead</th>
                  <th className="px-3 py-3">State</th>
                  <th className="px-3 py-3">Debt</th>
                  <th className="px-3 py-3">Status</th>
                  <th className="px-3 py-3">Rule result</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {visibleLeads.length === 0 ? (
                  <tr>
                    <td colSpan={8} className="px-4 py-8 text-center text-muted">
                      No leads in this filter. Click &ldquo;Load 50-lead pool&rdquo; above to seed 50 leads.
                    </td>
                  </tr>
                ) : (
                  visibleLeads.map((l) => {
                    const id = l.external_id ?? "";
                    const debt = l.attributes.listed_debt;
                    return (
                      <tr key={id} className="odd:bg-surface-2">
                        <td className="px-4 py-2.5">
                          <input
                            type="checkbox"
                            checked={selectedIds.has(id)}
                            onChange={() => toggleOne(id)}
                            aria-label={`Select ${id}`}
                          />
                        </td>
                        <td className="px-3 py-2.5 font-mono text-xs text-muted">{id}</td>
                        <td className="px-3 py-2.5 font-medium">
                          {[l.first_name, l.last_name].filter(Boolean).join(" ") || "—"}
                        </td>
                        <td className="px-3 py-2.5 text-muted">{l.state ?? "—"}</td>
                        <td className="px-3 py-2.5 font-mono text-xs">
                          {debt ? `$${Number(debt).toLocaleString("en-AU")}` : "—"}
                        </td>
                        <td className="px-3 py-2.5">
                          <Badge tone={STATUS_TONE[l.status] ?? "neutral"}>{l.status}</Badge>
                        </td>
                        <td className="px-3 py-2.5 text-xs text-muted">
                          {l.reason_codes.length > 0
                            ? l.reason_codes.map((c) => reasonLabel(c, debug)).join(", ")
                            : "Passes screening"}
                        </td>
                        <td className="px-4 py-2.5 text-right">
                          <button
                            onClick={() => {
                              setActiveLeadId(id);
                              setTab("runner");
                            }}
                            className="text-xs font-semibold text-accent-ink hover:underline"
                          >
                            Step through →
                          </button>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 2: STEP RUNNER (FOCUSED) */}
      {tab === "runner" && (
        <div className="mt-6 flex flex-col gap-4">
          <Card className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-3">
              <label htmlFor="runner-lead" className="text-sm text-muted">
                Lead
              </label>
              <select
                id="runner-lead"
                value={activeLeadId}
                onChange={(e) => setActiveLeadId(e.target.value)}
                className="min-w-64 rounded-lg bg-surface-2 px-3 py-2 text-sm text-ink outline-none"
              >
                {leads.map((l) => (
                  <option key={l.external_id} value={l.external_id ?? ""}>
                    {l.external_id} · {[l.first_name, l.last_name].filter(Boolean).join(" ") || "Unnamed"} ({l.status})
                  </option>
                ))}
              </select>
              {activeLead && (
                <Badge tone={STATUS_TONE[activeLead.status] ?? "neutral"}>{activeLead.status}</Badge>
              )}
              {activeLead?.attributes.listed_debt && (
                <span className="text-xs text-muted">
                  Listed debt: ${Number(activeLead.attributes.listed_debt).toLocaleString("en-AU")}
                </span>
              )}
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                variant="ghost"
                disabled={!activeLeadId || busy}
                onClick={() =>
                  void runAction(
                    "book_callback",
                    { callback_at: new Date(Date.now() + 86_400_000).toISOString() },
                    activeLeadId,
                  )
                }
              >
                Callback
              </Button>
              <Button
                variant="ghost"
                disabled={!activeLeadId || busy}
                onClick={() => void runAction("mark_dnc", {}, activeLeadId)}
              >
                Mark DNC
              </Button>
              <Button
                variant="ghost"
                disabled={!activeLeadId || busy}
                onClick={() => void runAction("reset_ready", {}, activeLeadId)}
              >
                Reset
              </Button>
            </div>
          </Card>

          {!activeLead ? (
            <Card>
              <p className="text-sm text-muted">No leads loaded yet. Load the 50-lead pool first.</p>
            </Card>
          ) : (
            <div className="grid gap-4 lg:grid-cols-[0.9fr_1.3fr]">
              {/* Compact stepper */}
              <Card>
                <Eyebrow>Steps ({flowCfg.flow.length})</Eyebrow>
                <ol className="mt-3 space-y-1.5">
                  {flowCfg.flow.map((step, i) => {
                    const val = step.slot ? wbState?.slots[step.slot] : undefined;
                    const isCurrent = !wbState?.outcome && currentStep?.id === step.id;
                    const done = val !== undefined && (!isCurrent || Boolean(wbState?.outcome));
                    return (
                      <li
                        key={step.id}
                        className={cx(
                          "flex items-center justify-between rounded-lg px-3 py-2 text-sm",
                          isCurrent && "bg-accent-soft",
                        )}
                      >
                        <div className="flex items-center gap-2.5">
                          <span
                            className={cx(
                              "font-mono text-xs font-bold",
                              done ? "text-delivery" : isCurrent ? "text-accent-ink" : "text-faint",
                            )}
                          >
                            {done ? "✓" : String(i + 1).padStart(2, "0")}
                          </span>
                          <span className={isCurrent || done ? "text-ink" : "text-muted"}>
                            {slotLabel(step.id)}
                          </span>
                        </div>
                        {val !== undefined && (
                          <span className="font-mono text-xs text-ink">{String(val)}</span>
                        )}
                      </li>
                    );
                  })}
                </ol>
                {typeof wbState?.slots.program_payment_usd === "number" && (
                  <p className="mt-4 text-xs text-muted">
                    Computed program payment:{" "}
                    <strong className="text-ink">
                      ${wbState.slots.program_payment_usd.toLocaleString("en-AU")}/mo
                    </strong>
                  </p>
                )}
              </Card>

              {/* Single focused active step or final outcome */}
              <div className="flex flex-col gap-4">
                {wbState?.outcome ? (
                  <Card>
                    <Eyebrow>Qualification Outcome</Eyebrow>
                    <div className="mt-3 flex flex-wrap items-center gap-3">
                      <Badge tone={wbState.outcome === "transferred" ? "delivery" : "external"}>
                        {wbState.outcome.replaceAll("_", " ")}
                      </Badge>
                      {wbState.disqualify_reason && (
                        <Badge tone="danger">{reasonLabel(wbState.disqualify_reason, debug)}</Badge>
                      )}
                    </div>
                    {typeof lastDecision?.approved_line === "string" && (
                      <p className="mt-4 rounded-lg bg-surface-2 p-3 text-sm text-ink">
                        &ldquo;{lastDecision.approved_line}&rdquo;
                      </p>
                    )}
                    <div className="mt-4">
                      <Button
                        variant="ghost"
                        disabled={busy}
                        onClick={() => void runAction("reset_ready", {}, activeLeadId)}
                      >
                        Run again (Reset)
                      </Button>
                    </div>
                  </Card>
                ) : currentStep ? (
                  <Card>
                    <div className="flex items-center justify-between gap-2">
                      <Eyebrow>Active Step · {slotLabel(currentStep.id)}</Eyebrow>
                      {currentRule && (
                        <Badge tone="external">
                          {currentRule.op} {currentRule.value !== null ? String(currentRule.value) : ""}
                        </Badge>
                      )}
                    </div>
                    <p className="mt-3 text-base font-medium text-ink">{currentStep.ask}</p>

                    <div className="mt-5 flex flex-wrap items-center gap-2">
                      {currentStep.slot_type === "bool" ? (
                        <>
                          <Button
                            disabled={busy}
                            onClick={() =>
                              void runAction(
                                "step_answer",
                                { slot: currentStep.slot, value: "yes", caller_utterance: "Yes" },
                                activeLeadId,
                              )
                            }
                          >
                            Yes
                          </Button>
                          <Button
                            variant="ghost"
                            disabled={busy}
                            onClick={() =>
                              void runAction(
                                "step_answer",
                                { slot: currentStep.slot, value: "no", caller_utterance: "No" },
                                activeLeadId,
                              )
                            }
                          >
                            No
                          </Button>
                        </>
                      ) : currentStep.slot_type === "enum" ? (
                        currentStep.enum_values.map((choice) => (
                          <Button
                            key={choice}
                            variant="ghost"
                            disabled={busy}
                            onClick={() =>
                              void runAction(
                                "step_answer",
                                {
                                  slot: currentStep.slot,
                                  value: choice,
                                  caller_utterance: choice,
                                },
                                activeLeadId,
                              )
                            }
                          >
                            {choice.replaceAll("_", " ")}
                          </Button>
                        ))
                      ) : (
                        <>
                          <input
                            type={
                              currentStep.slot_type === "int" || currentStep.slot_type === "int_usd"
                                ? "number"
                                : "text"
                            }
                            value={stepInput}
                            onChange={(e) => setStepInput(e.target.value)}
                            placeholder={
                              currentStep.slot_type === "int_usd"
                                ? "Enter USD amount (e.g. 24000)"
                                : "Enter answer…"
                            }
                            className="min-w-60 rounded-lg bg-surface-2 px-3 py-2 text-sm text-ink outline-none focus:ring-2 focus:ring-accent"
                          />
                          <Button
                            disabled={busy || !stepInput.trim()}
                            onClick={() =>
                              void runAction(
                                "step_answer",
                                {
                                  slot: currentStep.slot,
                                  value: stepInput,
                                  caller_utterance: stepInput,
                                },
                                activeLeadId,
                              )
                            }
                          >
                            {busy ? "Running…" : "Submit step →"}
                          </Button>
                        </>
                      )}
                    </div>

                    {lastDecision && (
                      <div className="mt-5 rounded-lg bg-surface-2 p-3 text-xs text-muted">
                        <span className="font-semibold text-accent-ink">
                          {String(lastDecision.intent)}
                        </span>{" "}
                        · {String(lastDecision.instructions)}
                      </div>
                    )}
                  </Card>
                ) : null}
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB 3: RULES & STEPS BUILDER */}
      {tab === "rules" && (
        <div className="mt-6 flex flex-col gap-4">
          <Card className="flex flex-wrap items-center justify-between gap-4">
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={draft.is_active}
                disabled={!isAdmin}
                onChange={(e) => setDraft({ ...draft, is_active: e.target.checked })}
              />
              <span>Apply these rules to Lead Pool screening &amp; live voice calls</span>
            </label>
            {isAdmin ? (
              <div className="flex flex-wrap gap-2">
                <Button variant="ghost" disabled={saving} onClick={() => void resetRules()}>
                  Reset to YAML
                </Button>
                <Button disabled={saving} onClick={() => void saveRules()}>
                  {saving ? "Saving…" : "Save rules"}
                </Button>
              </div>
            ) : (
              <Badge tone="external">Read only (admin required)</Badge>
            )}
          </Card>

          {(
            [
              ["lead_rules", "Lead Pool Screening Rules (evaluated at import & Qualify selected)"],
              ["rules", "Call-Time Step Rules (evaluated per answer in Step Runner & calls)"],
            ] as const
          ).map(([field, title]) => (
            <Card key={field}>
              <div className="flex items-center justify-between">
                <Eyebrow>{title}</Eyebrow>
                {isAdmin && (
                  <Button
                    variant="ghost"
                    onClick={() =>
                      setDraft({
                        ...draft,
                        [field]: [
                          ...draft[field],
                          {
                            id: `rule_${draft[field].length + 1}`,
                            slot: draft.flow[0]?.slot ?? "listed_debt",
                            op: "gte",
                            value: 7000,
                            reason_code: "failed_rule",
                            educate_attempts: 0,
                          },
                        ],
                      })
                    }
                  >
                    + Add rule
                  </Button>
                )}
              </div>
              <div className="mt-3 space-y-2">
                {draft[field].map((rule, i) => (
                  <div
                    key={`${rule.id}-${i}`}
                    className="grid gap-2 rounded-lg bg-surface-2 p-3 md:grid-cols-6"
                  >
                    <label className="flex flex-col gap-1 text-[11px] text-muted">
                      Slot
                      <input
                        value={rule.slot}
                        disabled={!isAdmin}
                        onChange={(e) => {
                          const list = [...draft[field]];
                          list[i] = { ...rule, slot: e.target.value };
                          setDraft({ ...draft, [field]: list });
                        }}
                        className="rounded bg-surface px-2 py-1.5 font-mono text-xs text-ink outline-none"
                      />
                    </label>
                    <label className="flex flex-col gap-1 text-[11px] text-muted">
                      Operator
                      <select
                        value={rule.op}
                        disabled={!isAdmin}
                        onChange={(e) => {
                          const op = e.target.value;
                          const list = [...draft[field]];
                          list[i] = {
                            ...rule,
                            op,
                            value: parseRuleInput(op, formatRuleValue(rule)),
                          };
                          setDraft({ ...draft, [field]: list });
                        }}
                        className="rounded bg-surface px-2 py-1.5 text-xs text-ink outline-none"
                      >
                        {RULE_OPS.map((op) => (
                          <option key={op} value={op}>
                            {op}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="flex flex-col gap-1 text-[11px] text-muted">
                      Threshold / Value
                      <input
                        value={formatRuleValue(rule)}
                        disabled={!isAdmin || rule.op === "is_true"}
                        placeholder={rule.op === "is_true" ? "true" : "value"}
                        onChange={(e) => {
                          const list = [...draft[field]];
                          list[i] = { ...rule, value: parseRuleInput(rule.op, e.target.value) };
                          setDraft({ ...draft, [field]: list });
                        }}
                        className="rounded bg-surface px-2 py-1.5 font-mono text-xs text-ink outline-none"
                      />
                    </label>
                    <label className="flex flex-col gap-1 text-[11px] text-muted md:col-span-2">
                      Fail Reason Code
                      <input
                        value={rule.reason_code}
                        disabled={!isAdmin}
                        onChange={(e) => {
                          const list = [...draft[field]];
                          list[i] = { ...rule, reason_code: e.target.value };
                          setDraft({ ...draft, [field]: list });
                        }}
                        className="rounded bg-surface px-2 py-1.5 font-mono text-xs text-ink outline-none"
                      />
                    </label>
                    <div className="flex items-end justify-between gap-2">
                      {field === "rules" && (
                        <label className="flex flex-col gap-1 text-[11px] text-muted">
                          Educate
                          <input
                            type="number"
                            min={0}
                            max={3}
                            disabled={!isAdmin}
                            value={rule.educate_attempts}
                            onChange={(e) => {
                              const list = [...draft[field]];
                              list[i] = { ...rule, educate_attempts: Number(e.target.value) || 0 };
                              setDraft({ ...draft, [field]: list });
                            }}
                            className="w-16 rounded bg-surface px-2 py-1.5 font-mono text-xs text-ink outline-none"
                          />
                        </label>
                      )}
                      {isAdmin && (
                        <button
                          onClick={() =>
                            setDraft({
                              ...draft,
                              [field]: draft[field].filter((_, idx) => idx !== i),
                            })
                          }
                          className="pb-1.5 text-xs text-danger hover:underline"
                        >
                          Remove
                        </button>
                      )}
                    </div>
                  </div>
                ))}
              </div>
            </Card>
          ))}

          <Card>
            <div className="flex items-center justify-between">
              <Eyebrow>Call Flow Steps ({draft.flow.length})</Eyebrow>
              {isAdmin && (
                <div className="flex gap-2">
                  <Button
                    variant="ghost"
                    onClick={() =>
                      setDraft({
                        ...draft,
                        flow: draft.flow.map((s, i, arr) => ({
                          ...s,
                          next: i < arr.length - 1 ? arr[i + 1].id : null,
                        })),
                      })
                    }
                  >
                    Auto-link order
                  </Button>
                  <Button
                    variant="ghost"
                    onClick={() =>
                      setDraft({
                        ...draft,
                        flow: [
                          ...draft.flow,
                          {
                            id: `step_${draft.flow.length + 1}`,
                            ask: "Ask the qualifying question.",
                            slot: `slot_${draft.flow.length + 1}`,
                            slot_type: "text",
                            enum_values: [],
                            next: null,
                          },
                        ],
                      })
                    }
                  >
                    + Add step
                  </Button>
                </div>
              )}
            </div>
            <div className="mt-3 space-y-2">
              {draft.flow.map((step, i) => (
                <div key={`${step.id}-${i}`} className="grid gap-2 rounded-lg bg-surface-2 p-3 md:grid-cols-6">
                  <label className="flex flex-col gap-1 text-[11px] text-muted">
                    Step ID
                    <input
                      value={step.id}
                      disabled={!isAdmin}
                      onChange={(e) => {
                        const list = [...draft.flow];
                        list[i] = { ...step, id: e.target.value };
                        setDraft({ ...draft, flow: list });
                      }}
                      className="rounded bg-surface px-2 py-1.5 font-mono text-xs text-ink outline-none"
                    />
                  </label>
                  <label className="flex flex-col gap-1 text-[11px] text-muted">
                    Slot
                    <input
                      value={step.slot ?? ""}
                      disabled={!isAdmin}
                      onChange={(e) => {
                        const list = [...draft.flow];
                        list[i] = { ...step, slot: e.target.value || null };
                        setDraft({ ...draft, flow: list });
                      }}
                      className="rounded bg-surface px-2 py-1.5 font-mono text-xs text-ink outline-none"
                    />
                  </label>
                  <label className="flex flex-col gap-1 text-[11px] text-muted">
                    Type
                    <select
                      value={step.slot_type ?? ""}
                      disabled={!isAdmin}
                      onChange={(e) => {
                        const list = [...draft.flow];
                        list[i] = { ...step, slot_type: e.target.value || null };
                        setDraft({ ...draft, flow: list });
                      }}
                      className="rounded bg-surface px-2 py-1.5 text-xs text-ink outline-none"
                    >
                      <option value="">none</option>
                      {SLOT_TYPES.map((t) => (
                        <option key={t} value={t}>
                          {t}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="flex flex-col gap-1 text-[11px] text-muted md:col-span-2">
                    Prompt / Question
                    <input
                      value={step.ask}
                      disabled={!isAdmin}
                      onChange={(e) => {
                        const list = [...draft.flow];
                        list[i] = { ...step, ask: e.target.value };
                        setDraft({ ...draft, flow: list });
                      }}
                      className="rounded bg-surface px-2 py-1.5 text-xs text-ink outline-none"
                    />
                  </label>
                  <div className="flex items-end justify-between gap-2">
                    <label className="flex flex-col gap-1 text-[11px] text-muted">
                      Next
                      <input
                        value={step.next ?? ""}
                        disabled={!isAdmin}
                        placeholder="transfer"
                        onChange={(e) => {
                          const list = [...draft.flow];
                          list[i] = { ...step, next: e.target.value || null };
                          setDraft({ ...draft, flow: list });
                        }}
                        className="w-24 rounded bg-surface px-2 py-1.5 font-mono text-xs text-ink outline-none"
                      />
                    </label>
                    {isAdmin && draft.flow.length > 1 && (
                      <button
                        onClick={() =>
                          setDraft({ ...draft, flow: draft.flow.filter((_, idx) => idx !== i) })
                        }
                        className="pb-1.5 text-xs text-danger hover:underline"
                      >
                        Remove
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </Card>
        </div>
      )}
    </>
  );
}
