"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useConsole } from "@/components/console-context";
import { Badge, Button, Card, ErrorNote, Eyebrow, PageHeader, Stat, cx } from "@/components/ui";
import {
  api,
  type CallState,
  type FlowConfigUpdate,
  type FlowConfigView,
  type Lead,
  type LeadList,
  type QualificationEvent,
  type QualificationRun,
  type Rule,
  type WorkbenchState,
} from "@/lib/api";
import { fmtDateTime, reasonLabel, slotLabel } from "@/lib/labels";

const SLOT_TYPES = ["bool", "int_usd", "int", "enum", "text"] as const;
const RULE_OPS = ["is_true", "gte", "lte", "eq", "in"] as const;

const STATUS_TONE: Record<string, "neutral" | "accent" | "delivery" | "danger" | "external"> = {
  queued: "neutral",
  running: "external",
  done: "delivery",
  failed: "danger",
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

  const [tab, setTab] = useState<"workbench" | "builder">("workbench");
  const [flowCfg, setFlowCfg] = useState<FlowConfigView | null>(null);
  const [draft, setDraft] = useState<FlowConfigUpdate | null>(null);
  const [leads, setLeads] = useState<Lead[]>([]);
  const [selectedLead, setSelectedLead] = useState("");
  const [wbState, setWbState] = useState<CallState | null>(null);
  const [wbConvId, setWbConvId] = useState<string | null>(null);
  const [stepValues, setStepValues] = useState<Record<string, string>>({});
  const [runs, setRuns] = useState<QualificationRun[]>([]);
  const [streamEvents, setStreamEvents] = useState<QualificationEvent[]>([]);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const sseRef = useRef<EventSource | null>(null);

  const loadAll = useCallback(async () => {
    const [cfg, leadRes, runList] = await Promise.all([
      api<FlowConfigView>(`${base}/flows/${packId}`),
      api<LeadList>(`/tenants/${tenant.tenant_id}/leads?limit=200`),
      api<QualificationRun[]>(`${base}/actions?limit=30`),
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
    const validLeads = leadRes.leads.filter((l) => Boolean(l.external_id));
    setLeads(validLeads);
    setSelectedLead((prev) => prev || validLeads[0]?.external_id || "");
    setRuns(runList);
  }, [base, packId, tenant.tenant_id]);

  const loadWorkbench = useCallback(
    async (leadId: string) => {
      if (!leadId) {
        setWbState(null);
        setWbConvId(null);
        return;
      }
      const res = await api<WorkbenchState>(`${base}/workbench/${encodeURIComponent(leadId)}`);
      setWbConvId(res.conversation_id);
      setWbState(res.state);
    },
    [base],
  );

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      api<FlowConfigView>(`${base}/flows/${packId}`),
      api<LeadList>(`/tenants/${tenant.tenant_id}/leads?limit=200`),
      api<QualificationRun[]>(`${base}/actions?limit=30`),
    ])
      .then(([cfg, leadRes, runList]) => {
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
        const validLeads = leadRes.leads.filter((l) => Boolean(l.external_id));
        setLeads(validLeads);
        setSelectedLead((prev) => prev || validLeads[0]?.external_id || "");
        setRuns(runList);
      })
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [base, packId, tenant.tenant_id]);

  useEffect(() => {
    if (!selectedLead) return;
    let cancelled = false;
    api<WorkbenchState>(`${base}/workbench/${encodeURIComponent(selectedLead)}`)
      .then((res) => {
        if (cancelled) return;
        setWbConvId(res.conversation_id);
        setWbState(res.state);
      })
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [base, selectedLead]);

  useEffect(() => {
    sseRef.current?.close();
    const es = new EventSource(`/api${base}/events`);
    es.addEventListener("qualification", (e) => {
      const evt = JSON.parse((e as MessageEvent<string>).data) as QualificationEvent;
      setStreamEvents((prev) => [evt, ...prev].slice(0, 40));
      if (evt.status === "done" || evt.status === "failed") {
        void loadAll();
        if (evt.lead_id && evt.lead_id === selectedLead) {
          void loadWorkbench(evt.lead_id);
        }
      }
    });
    sseRef.current = es;
    return () => {
      es.close();
    };
  }, [base, loadAll, loadWorkbench, selectedLead]);

  const currentLead = useMemo(
    () => leads.find((l) => l.external_id === selectedLead) ?? null,
    [leads, selectedLead],
  );

  async function dispatchAction(
    action: string,
    payload: Record<string, unknown> = {},
    targetLeadId: string | null = selectedLead || null,
  ) {
    setBusyAction(action);
    setError(null);
    setNotice(null);
    try {
      const res = await api<{ run_id: string; status: string }>(`${base}/actions`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          pack_id: packId,
          lead_id: targetLeadId,
          action,
          payload,
        }),
      });
      setNotice(`Worker job ${action} (${res.status}) · ${res.run_id.slice(0, 8)}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Action failed");
    } finally {
      setBusyAction(null);
    }
  }

  async function saveDraft() {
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
      setNotice(
        saved.is_active
          ? "Saved and activated for live calls & lead screening."
          : "Saved draft (inactive — YAML baseline remains live).",
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to save flow");
    } finally {
      setSaving(false);
    }
  }

  async function resetToYaml() {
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
      setNotice("Reverted to git YAML baseline.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Reset failed");
    } finally {
      setSaving(false);
    }
  }

  if (!flowCfg || !draft) {
    return error ? <ErrorNote message={error} /> : <p className="text-muted">Loading…</p>;
  }

  const activeRuleBySlot = new Map(flowCfg.rules.map((r) => [r.slot, r]));

  return (
    <>
      <PageHeader
        eyebrow="Lead qualification · worker-backed"
        title="Qualification"
        accent="workbench"
        meta={`${packId} · ${flowCfg.source === "db" && flowCfg.is_active ? "custom active flow" : "YAML baseline"} · actions execute in arq worker and stream via SSE`}
        actions={
          <Button
            variant="ghost"
            disabled={busyAction !== null}
            onClick={() => void dispatchAction("re_screen_batch", {}, null)}
          >
            {busyAction === "re_screen_batch" ? "Queueing…" : "Re-screen all leads"}
          </Button>
        }
      />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat value={flowCfg.flow.length} label="Qualification steps" tone="accent" />
        <Stat value={flowCfg.rules.length} label="Call-time rules" />
        <Stat value={flowCfg.lead_rules.length} label="Import lead rules" />
        <Stat
          value={runs.filter((r) => r.status === "done").length}
          label="Recent worker runs"
          tone="delivery"
        />
      </div>

      {error && (
        <div className="mt-4">
          <ErrorNote message={error} />
        </div>
      )}
      {notice && (
        <div className="mt-4 rounded-lg bg-delivery-soft px-4 py-3 text-sm text-delivery">
          {notice}
        </div>
      )}

      <div className="mt-8 flex items-center gap-6">
        {(
          [
            ["workbench", "Action workbench"],
            ["builder", "Abstract step & rule builder"],
          ] as const
        ).map(([key, label]) => (
          <button
            key={key}
            onClick={() => setTab(key)}
            className={cx(
              "pb-1 text-sm",
              tab === key ? "font-semibold text-ink" : "text-muted hover:text-ink",
            )}
          >
            {label}
            {tab === key && <span className="mt-1 block h-0.5 rounded bg-accent-ink" />}
          </button>
        ))}
      </div>

      {tab === "workbench" ? (
        <div className="mt-6 grid gap-4 lg:grid-cols-[1.45fr_1fr]">
          <div className="flex flex-col gap-4">
            <Card className="flex flex-wrap items-center gap-3">
              <label htmlFor="wb-lead" className="text-sm text-muted">
                Lead
              </label>
              <select
                id="wb-lead"
                value={selectedLead}
                onChange={(e) => setSelectedLead(e.target.value)}
                className="min-w-60 rounded-lg bg-surface-2 px-3 py-2 text-sm text-ink outline-none"
              >
                {leads.map((l) => (
                  <option key={l.external_id} value={l.external_id ?? ""}>
                    {l.external_id} · {[l.first_name, l.last_name].filter(Boolean).join(" ")} ·{" "}
                    {l.status}
                  </option>
                ))}
              </select>
              {currentLead && (
                <Badge
                  tone={
                    currentLead.status === "ready"
                      ? "delivery"
                      : currentLead.status === "rejected"
                        ? "danger"
                        : "accent"
                  }
                >
                  {currentLead.status}
                </Badge>
              )}
              <div className="ml-auto flex flex-wrap gap-2">
                <Button
                  variant="ghost"
                  disabled={!selectedLead || busyAction !== null}
                  onClick={() => void dispatchAction("re_screen_batch")}
                >
                  Re-screen
                </Button>
                <Button
                  variant="ghost"
                  disabled={!selectedLead || busyAction !== null}
                  onClick={() =>
                    void dispatchAction("book_callback", {
                      callback_at: new Date(Date.now() + 86_400_000).toISOString(),
                    })
                  }
                >
                  Book callback
                </Button>
                <Button
                  variant="ghost"
                  disabled={!selectedLead || busyAction !== null}
                  onClick={() => void dispatchAction("mark_dnc")}
                >
                  Mark DNC
                </Button>
                <Button
                  variant="ghost"
                  disabled={!selectedLead || busyAction !== null}
                  onClick={() => void dispatchAction("reset_ready")}
                >
                  Reset
                </Button>
              </div>
            </Card>

            {currentLead && (
              <Card className="flex flex-wrap items-center gap-4 text-xs text-muted">
                <span>
                  Phone <strong className="font-mono text-ink">{currentLead.phone_e164 ?? "—"}</strong>
                </span>
                <span>
                  State <strong className="text-ink">{currentLead.state ?? "—"}</strong>
                </span>
                <span>
                  TZ <strong className="text-ink">{currentLead.timezone ?? "—"}</strong>
                </span>
                {Object.entries(currentLead.attributes).map(([k, v]) => (
                  <span key={k}>
                    {slotLabel(k)} <strong className="text-ink">{v}</strong>
                  </span>
                ))}
                {currentLead.reason_codes.length > 0 && (
                  <span className="text-danger">
                    {currentLead.reason_codes.map((r) => reasonLabel(r, debug)).join(", ")}
                  </span>
                )}
              </Card>
            )}

            {wbState && (
              <Card className="flex flex-wrap items-center gap-3">
                <Eyebrow>Workbench State</Eyebrow>
                <Badge tone="accent">{wbState.state}</Badge>
                {wbState.outcome && (
                  <Badge tone={wbState.outcome === "transferred" ? "delivery" : "external"}>
                    {wbState.outcome}
                  </Badge>
                )}
                {wbState.disqualify_reason && (
                  <Badge tone="danger">{reasonLabel(wbState.disqualify_reason, debug)}</Badge>
                )}
                {debug && wbConvId && (
                  <span className="ml-auto font-mono text-xs text-faint">{wbConvId}</span>
                )}
              </Card>
            )}

            <div className="flex flex-col gap-3">
              {flowCfg.flow.map((step, idx) => {
                const slotVal = step.slot ? wbState?.slots[step.slot] : undefined;
                const isCurrent =
                  !wbState?.outcome && (wbState ? wbState.state === step.id : idx === 0);
                const rule = step.slot ? activeRuleBySlot.get(step.slot) : undefined;
                const inputVal = stepValues[step.id] ?? "";

                return (
                  <Card
                    key={step.id}
                    className={cx(
                      "transition",
                      isCurrent && "ring-1 ring-accent-ink",
                    )}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-baseline gap-3">
                        <span className="text-xl font-bold text-accent-ink tabular-nums">
                          {String(idx + 1).padStart(2, "0")}
                        </span>
                        <span className="font-semibold">{slotLabel(step.id)}</span>
                        {isCurrent && <Badge tone="accent">current step</Badge>}
                        {slotVal !== undefined && (
                          <Badge tone="delivery">recorded: {String(slotVal)}</Badge>
                        )}
                      </div>
                      {rule && (
                        <Badge tone="external">
                          {rule.op} {rule.value !== null ? String(rule.value) : ""}
                          {rule.educate_attempts > 0 && ` · educate ${rule.educate_attempts}x`}
                        </Badge>
                      )}
                    </div>
                    <p className="mt-2 text-sm text-muted">{step.ask}</p>

                    <div className="mt-4 flex flex-wrap items-center gap-2">
                      {step.slot_type === "bool" ? (
                        <>
                          <Button
                            variant={isCurrent ? "primary" : "ghost"}
                            disabled={!selectedLead || !isCurrent || busyAction !== null}
                            onClick={() =>
                              void dispatchAction("step_answer", {
                                slot: step.slot,
                                value: "yes",
                                event: "answer",
                                caller_utterance: "Yes",
                              })
                            }
                          >
                            Yes
                          </Button>
                          <Button
                            variant="ghost"
                            disabled={!selectedLead || !isCurrent || busyAction !== null}
                            onClick={() =>
                              void dispatchAction("step_answer", {
                                slot: step.slot,
                                value: "no",
                                event: "answer",
                                caller_utterance: "No",
                              })
                            }
                          >
                            No
                          </Button>
                        </>
                      ) : step.slot_type === "enum" ? (
                        step.enum_values.map((choice) => (
                          <Button
                            key={choice}
                            variant="ghost"
                            disabled={!selectedLead || !isCurrent || busyAction !== null}
                            onClick={() =>
                              void dispatchAction("step_answer", {
                                slot: step.slot,
                                value: choice,
                                event: "answer",
                                caller_utterance: choice,
                              })
                            }
                          >
                            {choice.replaceAll("_", " ")}
                          </Button>
                        ))
                      ) : (
                        <>
                          <input
                            type={step.slot_type === "int" || step.slot_type === "int_usd" ? "number" : "text"}
                            placeholder={
                              step.slot_type === "int_usd" ? "Amount in USD (e.g. 24000)" : "Enter value…"
                            }
                            value={inputVal}
                            disabled={!isCurrent}
                            onChange={(e) =>
                              setStepValues((prev) => ({ ...prev, [step.id]: e.target.value }))
                            }
                            className="min-w-56 rounded-lg bg-surface-2 px-3 py-2 text-sm text-ink outline-none focus:ring-2 focus:ring-accent"
                          />
                          <Button
                            variant={isCurrent ? "primary" : "ghost"}
                            disabled={!selectedLead || !isCurrent || !inputVal.trim() || busyAction !== null}
                            onClick={() =>
                              void dispatchAction("step_answer", {
                                slot: step.slot,
                                value: inputVal,
                                event: "answer",
                                caller_utterance: inputVal,
                              })
                            }
                          >
                            Run step action →
                          </Button>
                        </>
                      )}
                    </div>
                  </Card>
                );
              })}
            </div>
          </div>

          <div className="flex flex-col gap-4">
            <Card>
              <div className="flex items-center justify-between">
                <Eyebrow>Live Worker Stream (SSE)</Eyebrow>
                <Badge tone="delivery">connected</Badge>
              </div>
              <div className="mt-3 space-y-2 text-xs">
                {streamEvents.length === 0 ? (
                  <p className="text-muted">Trigger an action on a lead to see live arq worker events.</p>
                ) : (
                  streamEvents.slice(0, 8).map((ev, i) => (
                    <div key={`${ev.run_id}-${ev.status}-${i}`} className="rounded-lg bg-surface-2 px-3 py-2">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-ink">{ev.action}</span>
                        <Badge tone={STATUS_TONE[ev.status] ?? "neutral"}>{ev.status}</Badge>
                      </div>
                      <div className="mt-1 text-faint">
                        {ev.lead_id ? `lead ${ev.lead_id} · ` : ""}
                        {fmtDateTime(ev.at)}
                      </div>
                      {debug && Object.keys(ev.result).length > 0 && (
                        <pre className="mt-2 overflow-x-auto text-[11px] text-muted">
                          {JSON.stringify(ev.result, null, 2)}
                        </pre>
                      )}
                    </div>
                  ))
                )}
              </div>
            </Card>

            <Card>
              <Eyebrow>Recent Worker Runs</Eyebrow>
              <div className="mt-3 space-y-2 text-xs">
                {runs.length === 0 ? (
                  <p className="text-muted">No qualification actions recorded yet.</p>
                ) : (
                  runs.slice(0, 12).map((r) => (
                    <div key={r.run_id} className="flex items-center justify-between rounded-lg bg-surface-2 px-3 py-2">
                      <div>
                        <span className="font-mono text-ink">{r.action}</span>
                        <div className="text-faint">
                          {r.lead_id ? `lead ${r.lead_id} · ` : ""}
                          {fmtDateTime(r.created_at)}
                        </div>
                      </div>
                      <Badge tone={STATUS_TONE[r.status] ?? "neutral"}>{r.status}</Badge>
                    </div>
                  ))
                )}
              </div>
            </Card>
          </div>
        </div>
      ) : (
        <div className="mt-6 flex flex-col gap-4">
          <Card className="flex flex-wrap items-center justify-between gap-4">
            <div className="flex flex-wrap items-center gap-4">
              <label className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={draft.is_active}
                  disabled={!isAdmin}
                  onChange={(e) => setDraft({ ...draft, is_active: e.target.checked })}
                />
                <span>Active for live calls &amp; lead screening</span>
              </label>
              <Badge tone={draft.is_active ? "delivery" : "neutral"}>
                {draft.is_active ? "live override" : "draft only"}
              </Badge>
            </div>
            {isAdmin ? (
              <div className="flex flex-wrap gap-2">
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
                  Link sequential steps
                </Button>
                <Button variant="ghost" disabled={saving} onClick={() => void resetToYaml()}>
                  Reset to YAML
                </Button>
                <Button disabled={saving} onClick={() => void saveDraft()}>
                  {saving ? "Saving…" : "Save flow & rules"}
                </Button>
              </div>
            ) : (
              <Badge tone="external">Read only (admin required to edit)</Badge>
            )}
          </Card>

          <Card>
            <div className="flex items-center justify-between">
              <Eyebrow>Flow Steps ({draft.flow.length})</Eyebrow>
              {isAdmin && (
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
              )}
            </div>
            <div className="mt-4 space-y-3">
              {draft.flow.map((step, i) => (
                <div key={`${step.id}-${i}`} className="grid gap-3 rounded-lg bg-surface-2 p-4 md:grid-cols-6">
                  <input
                    value={step.id}
                    disabled={!isAdmin}
                    aria-label="Step ID"
                    placeholder="step_id"
                    onChange={(e) => {
                      const next = [...draft.flow];
                      next[i] = { ...step, id: e.target.value };
                      setDraft({ ...draft, flow: next });
                    }}
                    className="rounded bg-surface px-2.5 py-1.5 font-mono text-xs text-ink outline-none"
                  />
                  <input
                    value={step.slot ?? ""}
                    disabled={!isAdmin}
                    aria-label="Slot"
                    placeholder="slot_name"
                    onChange={(e) => {
                      const next = [...draft.flow];
                      next[i] = { ...step, slot: e.target.value || null };
                      setDraft({ ...draft, flow: next });
                    }}
                    className="rounded bg-surface px-2.5 py-1.5 font-mono text-xs text-ink outline-none"
                  />
                  <select
                    value={step.slot_type ?? ""}
                    disabled={!isAdmin}
                    aria-label="Slot type"
                    onChange={(e) => {
                      const next = [...draft.flow];
                      next[i] = { ...step, slot_type: e.target.value || null };
                      setDraft({ ...draft, flow: next });
                    }}
                    className="rounded bg-surface px-2.5 py-1.5 text-xs text-ink outline-none"
                  >
                    <option value="">none</option>
                    {SLOT_TYPES.map((t) => (
                      <option key={t} value={t}>
                        {t}
                      </option>
                    ))}
                  </select>
                  <input
                    value={step.next ?? ""}
                    disabled={!isAdmin}
                    aria-label="Next step"
                    placeholder="next (empty = transfer)"
                    onChange={(e) => {
                      const next = [...draft.flow];
                      next[i] = { ...step, next: e.target.value || null };
                      setDraft({ ...draft, flow: next });
                    }}
                    className="rounded bg-surface px-2.5 py-1.5 font-mono text-xs text-ink outline-none"
                  />
                  <input
                    value={step.ask}
                    disabled={!isAdmin}
                    aria-label="Ask prompt"
                    placeholder="Question instruction"
                    onChange={(e) => {
                      const next = [...draft.flow];
                      next[i] = { ...step, ask: e.target.value };
                      setDraft({ ...draft, flow: next });
                    }}
                    className="rounded bg-surface px-2.5 py-1.5 text-xs text-ink outline-none md:col-span-2"
                  />
                  {step.slot_type === "enum" && (
                    <input
                      value={step.enum_values.join(", ")}
                      disabled={!isAdmin}
                      placeholder="enum values (comma separated)"
                      onChange={(e) => {
                        const next = [...draft.flow];
                        next[i] = {
                          ...step,
                          enum_values: e.target.value
                            .split(",")
                            .map((x) => x.trim())
                            .filter(Boolean),
                        };
                        setDraft({ ...draft, flow: next });
                      }}
                      className="rounded bg-surface px-2.5 py-1.5 font-mono text-xs text-ink outline-none md:col-span-5"
                    />
                  )}
                  {isAdmin && draft.flow.length > 1 && (
                    <button
                      onClick={() =>
                        setDraft({ ...draft, flow: draft.flow.filter((_, idx) => idx !== i) })
                      }
                      className="text-left text-xs text-danger hover:underline"
                    >
                      Remove step
                    </button>
                  )}
                </div>
              ))}
            </div>
          </Card>

          {(
            [
              ["rules", "Call-Time Qualification Rules"],
              ["lead_rules", "Import Lead Pre-Qualification Rules"],
            ] as const
          ).map(([field, title]) => (
            <Card key={field}>
              <div className="flex items-center justify-between">
                <Eyebrow>
                  {title} ({draft[field].length})
                </Eyebrow>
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
                            op: "is_true",
                            value: null,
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
              <div className="mt-4 space-y-2">
                {draft[field].map((rule, i) => (
                  <div
                    key={`${rule.id}-${i}`}
                    className="grid gap-2 rounded-lg bg-surface-2 p-3 md:grid-cols-6"
                  >
                    <input
                      value={rule.id}
                      disabled={!isAdmin}
                      placeholder="rule id"
                      onChange={(e) => {
                        const list = [...draft[field]];
                        list[i] = { ...rule, id: e.target.value };
                        setDraft({ ...draft, [field]: list });
                      }}
                      className="rounded bg-surface px-2 py-1 font-mono text-xs text-ink outline-none"
                    />
                    <input
                      value={rule.slot}
                      disabled={!isAdmin}
                      placeholder="slot"
                      onChange={(e) => {
                        const list = [...draft[field]];
                        list[i] = { ...rule, slot: e.target.value };
                        setDraft({ ...draft, [field]: list });
                      }}
                      className="rounded bg-surface px-2 py-1 font-mono text-xs text-ink outline-none"
                    />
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
                      className="rounded bg-surface px-2 py-1 text-xs text-ink outline-none"
                    >
                      {RULE_OPS.map((op) => (
                        <option key={op} value={op}>
                          {op}
                        </option>
                      ))}
                    </select>
                    <input
                      value={formatRuleValue(rule)}
                      disabled={!isAdmin || rule.op === "is_true"}
                      placeholder={rule.op === "is_true" ? "n/a" : "value"}
                      onChange={(e) => {
                        const list = [...draft[field]];
                        list[i] = { ...rule, value: parseRuleInput(rule.op, e.target.value) };
                        setDraft({ ...draft, [field]: list });
                      }}
                      className="rounded bg-surface px-2 py-1 font-mono text-xs text-ink outline-none"
                    />
                    <input
                      value={rule.reason_code}
                      disabled={!isAdmin}
                      placeholder="reason_code"
                      onChange={(e) => {
                        const list = [...draft[field]];
                        list[i] = { ...rule, reason_code: e.target.value };
                        setDraft({ ...draft, [field]: list });
                      }}
                      className="rounded bg-surface px-2 py-1 font-mono text-xs text-ink outline-none"
                    />
                    <div className="flex items-center justify-between gap-2">
                      <input
                        type="number"
                        min={0}
                        max={3}
                        disabled={!isAdmin || field === "lead_rules"}
                        value={rule.educate_attempts}
                        onChange={(e) => {
                          const list = [...draft[field]];
                          list[i] = { ...rule, educate_attempts: Number(e.target.value) || 0 };
                          setDraft({ ...draft, [field]: list });
                        }}
                        className="w-16 rounded bg-surface px-2 py-1 font-mono text-xs text-ink outline-none"
                        title="Educate attempts"
                      />
                      {isAdmin && (
                        <button
                          onClick={() =>
                            setDraft({
                              ...draft,
                              [field]: draft[field].filter((_, idx) => idx !== i),
                            })
                          }
                          className="text-xs text-danger hover:underline"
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
        </div>
      )}
    </>
  );
}
