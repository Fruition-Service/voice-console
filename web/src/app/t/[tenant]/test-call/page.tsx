"use client";

import { ConversationProvider, useConversation } from "@elevenlabs/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useConsole } from "@/components/console-context";
import { Badge, Button, Card, ErrorNote, Eyebrow, PageHeader, cx } from "@/components/ui";
import {
  api,
  type CallState,
  type DecisionRecord,
  type FlowState,
  type Lead,
  type LeadList,
  type PackView,
  type SlotValue,
  type TestCallSession,
} from "@/lib/api";
import { reasonLabel, slotLabel } from "@/lib/labels";

type Turn = { id: number; role: "agent" | "user"; text: string };

export default function TestCallPage() {
  return (
    <ConversationProvider>
      <TestCall />
    </ConversationProvider>
  );
}

function TestCall() {
  const { tenant, debug } = useConsole();
  const base = `/tenants/${tenant.tenant_id}`;
  const [leads, setLeads] = useState<Lead[]>([]);
  const [leadId, setLeadId] = useState("");
  const [pack, setPack] = useState<PackView | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [decisions, setDecisions] = useState<DecisionRecord[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const events = useRef<EventSource | null>(null);

  const conversation = useConversation({
    onConnect: ({ conversationId: id }) => {
      setConversationId(id);
      setElapsed(0);
      watch(id);
    },
    onMessage: (m) =>
      setTurns((t) => [...t, { id: m.event_id ?? t.length, role: m.role, text: m.message }]),
    onError: (message) => setError(String(message)),
  });
  const live = conversation.status === "connected";

  const watch = useCallback(
    (id: string) => {
      events.current?.close();
      const es = new EventSource(`/api${base}/calls/${encodeURIComponent(id)}/events`);
      es.addEventListener("decision", (e) => {
        const record = JSON.parse((e as MessageEvent<string>).data) as DecisionRecord;
        setDecisions((d) =>
          d.some((x) => x.decision_id === record.decision_id) ? d : [...d, record],
        );
      });
      events.current = es;
    },
    [base],
  );

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      api<LeadList>(`${base}/leads?limit=200`),
      api<PackView>(`${base}/packs/${tenant.packs[0]}`),
    ])
      .then(([l, p]) => {
        if (cancelled) return;
        setLeads(l.leads.filter((x) => x.status !== "rejected" && x.external_id));
        setPack(p);
      })
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [base, tenant.packs]);

  useEffect(() => {
    if (!live) return;
    const t = setInterval(() => setElapsed((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, [live]);

  useEffect(() => {
    return () => {
      events.current?.close();
    };
  }, []);

  async function start() {
    setError(null);
    setStarting(true);
    try {
      await navigator.mediaDevices.getUserMedia({ audio: true });
      const session = await api<TestCallSession>(`${base}/test-call/session`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ lead_id: leadId || null }),
      });
      setTurns([]);
      setDecisions([]);
      setConversationId(null);
      conversation.startSession({
        signedUrl: session.signed_url,
        dynamicVariables: session.dynamic_variables,
      });
    } catch (e) {
      setError(
        e instanceof DOMException
          ? "Microphone access is needed for a test call."
          : e instanceof Error
            ? e.message
            : "Could not start the call",
      );
    } finally {
      setStarting(false);
    }
  }

  const latest = decisions.at(-1)?.state ?? null;

  return (
    <>
      <PageHeader
        eyebrow="Test call · browser"
        title="Talk to the agent"
        accent="as a lead"
        meta="Your microphone plays the lead. Every decide_next_step call shows up here as it happens."
      />

      <Card className="flex flex-wrap items-center gap-4">
        <label className="text-sm text-muted" htmlFor="lead">
          Lead
        </label>
        <select
          id="lead"
          value={leadId}
          onChange={(e) => setLeadId(e.target.value)}
          disabled={live}
          className="min-w-64 rounded-lg bg-surface-2 px-3 py-2 text-sm text-ink outline-none"
        >
          <option value="">No lead (first name “there”)</option>
          {leads.map((l) => (
            <option key={l.external_id} value={l.external_id ?? ""}>
              {l.external_id} · {[l.first_name, l.last_name].filter(Boolean).join(" ")} ·{" "}
              {l.status}
            </option>
          ))}
        </select>
        {live ? (
          <Button onClick={() => conversation.endSession()} variant="ghost">
            <span className="h-2.5 w-2.5 rounded-sm bg-danger" /> End call
          </Button>
        ) : (
          <Button onClick={start} disabled={starting || conversation.status === "connecting"}>
            <span className="h-2.5 w-2.5 rounded-full bg-white" />
            {starting || conversation.status === "connecting" ? "Connecting…" : "Start call"}
          </Button>
        )}
        <span className="font-mono text-sm tabular-nums text-muted">
          {String(Math.floor(elapsed / 60)).padStart(2, "0")}:
          {String(elapsed % 60).padStart(2, "0")}
        </span>
        {live && (
          <Badge tone={conversation.isSpeaking ? "accent" : "delivery"}>
            {conversation.isSpeaking ? "Agent speaking" : "Listening"}
          </Badge>
        )}
        {debug && conversationId && (
          <span className="ml-auto font-mono text-xs text-faint">{conversationId}</span>
        )}
      </Card>

      {error && (
        <div className="mt-4">
          <ErrorNote message={error} />
        </div>
      )}
      {latest?.outcome && <OutcomeBanner state={latest} debug={debug} />}

      <div className="mt-4 grid gap-3 lg:grid-cols-[1.4fr_1fr]">
        <Transcript turns={turns} live={live} />
        <Qualifier flow={pack?.pack.flow ?? []} state={latest} debug={debug} />
      </div>

      <Timeline decisions={decisions} debug={debug} live={live} />
    </>
  );
}

function OutcomeBanner({ state, debug }: { state: CallState; debug: boolean }) {
  const good = ["transferred", "meeting_booked", "follow_up"].includes(state.outcome ?? "");
  const fallback = state.outcome === "fallback_ended";
  return (
    <div
      className={cx(
        "mt-4 flex flex-wrap items-center gap-3 rounded-xl px-5 py-4",
        good ? "bg-delivery-soft" : fallback ? "bg-danger-soft" : "bg-external-soft",
      )}
    >
      <Eyebrow>Outcome</Eyebrow>
      <span
        className={cx(
          "font-bold",
          good ? "text-delivery" : fallback ? "text-danger" : "text-external",
        )}
      >
        {debug ? state.outcome : state.outcome?.replaceAll("_", " ")}
      </span>
      {state.disqualify_reason && (
        <span className="text-sm text-muted">· {reasonLabel(state.disqualify_reason, debug)}</span>
      )}
      {good && typeof state.slots.program_payment_usd === "number" && (
        <span className="text-sm text-muted">
          · program payment ${state.slots.program_payment_usd.toLocaleString("en-AU")}/mo
        </span>
      )}
    </div>
  );
}

function Transcript({ turns, live }: { turns: Turn[]; live: boolean }) {
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    // Braces matter: newer browsers return a Promise from scrollIntoView, and an effect
    // must return nothing or a cleanup function.
    end.current?.scrollIntoView({ block: "nearest" });
  }, [turns.length]);
  return (
    <Card className="flex h-[440px] flex-col">
      <Eyebrow>Transcript</Eyebrow>
      <div className="mt-3 flex-1 space-y-3 overflow-y-auto pr-2">
        {turns.length === 0 && (
          <p className="text-sm text-muted">
            {live ? "Waiting for the first words…" : "Start a call and speak as the lead."}
          </p>
        )}
        {turns.map((t, i) => (
          <div key={`${t.id}-${i}`} className="grid grid-cols-[56px_1fr] gap-3 text-sm">
            <span
              className={cx(
                "pt-0.5 text-[11px] uppercase tracking-[0.14em]",
                t.role === "agent" ? "text-accent-ink" : "text-muted",
              )}
            >
              {t.role === "agent" ? "Agent" : "Lead"}
            </span>
            <span className={t.role === "agent" ? "text-ink" : "text-muted"}>{t.text}</span>
          </div>
        ))}
        <div ref={end} />
      </div>
    </Card>
  );
}

function fmtSlot(value: SlotValue | undefined, slotType: string | null): string {
  if (value === undefined) return "";
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "number" && slotType === "int_usd") return `$${value.toLocaleString("en-AU")}`;
  return String(value).replaceAll("_", " ");
}

function Qualifier({
  flow,
  state,
  debug,
}: {
  flow: FlowState[];
  state: CallState | null;
  debug: boolean;
}) {
  const currentIndex = state ? flow.findIndex((f) => f.id === state.state) : 0;
  return (
    <Card>
      <Eyebrow>Qualifier</Eyebrow>
      <ol className="mt-3 space-y-1">
        {flow.map((step, i) => {
          const value = step.slot ? state?.slots[step.slot] : undefined;
          const done = value !== undefined && (i < currentIndex || state?.outcome != null);
          const current = !state?.outcome && i === currentIndex;
          return (
            <li
              key={step.id}
              className={cx(
                "grid grid-cols-[28px_1fr_auto] items-baseline gap-2 rounded-lg px-2 py-1.5 text-sm",
                current && "bg-accent-soft",
              )}
            >
              <span
                className={cx(
                  "font-bold tabular-nums",
                  done ? "text-delivery" : current ? "text-accent-ink" : "text-faint",
                )}
              >
                {done ? "✓" : String(i + 1).padStart(2, "0")}
              </span>
              <span className={done || current ? "text-ink" : "text-muted"}>
                {debug && step.slot ? step.slot : slotLabel(step.id)}
              </span>
              <span className="tabular-nums text-ink">{fmtSlot(value, step.slot_type)}</span>
            </li>
          );
        })}
      </ol>
      {state && typeof state.slots.program_payment_usd === "number" && (
        <p className="mt-3 px-2 text-xs text-muted">
          Program payment{" "}
          <span className="text-ink">
            ${state.slots.program_payment_usd.toLocaleString("en-AU")}/mo
          </span>
        </p>
      )}
      {state && state.objections.length > 0 && (
        <div className="mt-3 flex flex-wrap gap-1.5 px-2">
          {state.objections.map((o, i) => (
            <Badge key={`${o}-${i}`} tone="external">
              {debug ? o : slotLabel(o)}
            </Badge>
          ))}
        </div>
      )}
      {!state && (
        <p className="mt-3 px-2 text-xs text-muted">Fills in as the agent reports answers.</p>
      )}
    </Card>
  );
}

function latencyTone(ms: number): string {
  if (ms <= 300) return "text-delivery";
  if (ms <= 800) return "text-external";
  return "text-danger";
}

function Timeline({
  decisions,
  debug,
  live,
}: {
  decisions: DecisionRecord[];
  debug: boolean;
  live: boolean;
}) {
  return (
    <div className="mt-10">
      <Eyebrow>Decisions · decide_next_step</Eyebrow>
      {decisions.length === 0 ? (
        <p className="mt-3 text-sm text-muted">
          {live
            ? "No decisions yet. The agent calls the tool after each answer. If nothing appears after the first answer, check the tool URL in docs/setup/test-agent.md."
            : "Decisions appear here during a call."}
        </p>
      ) : (
        <div className="mt-3 overflow-hidden rounded-xl bg-surface">
          {decisions.map((d) => (
            <div key={d.decision_id} className="px-5 py-3 text-sm odd:bg-surface-2">
              <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
                <span className="font-mono text-xs text-faint">
                  {new Date(d.at).toLocaleTimeString("en-AU", { hour12: false })}
                </span>
                <span className="font-semibold">{d.event.replaceAll("_", " ")}</span>
                {d.value && <span className="text-muted">“{d.value}”</span>}
                {d.category && <Badge tone="external">{d.category}</Badge>}
                <span className="text-faint">→</span>
                <Badge tone={d.response.is_fallback ? "danger" : "accent"}>
                  {d.response.intent}
                </Badge>
                <span className="text-muted">
                  step {debug ? d.response.state : slotLabel(d.response.state)}
                </span>
                {d.response.allowed_next_actions.map((a) => (
                  <Badge key={a}>{a}</Badge>
                ))}
                <span className={cx("ml-auto font-mono text-xs", latencyTone(d.latency_ms))}>
                  {d.latency_ms} ms
                </span>
              </div>
              <p className="mt-1 text-muted">{d.response.instructions}</p>
              {d.response.approved_line && (
                <p className="mt-1 text-ink">
                  <span className="text-[11px] uppercase tracking-[0.14em] text-accent-ink">
                    Say{" "}
                  </span>
                  “{d.response.approved_line}”
                </p>
              )}
              {debug && (
                <details className="mt-2">
                  <summary className="cursor-pointer text-xs text-faint">Raw</summary>
                  <pre className="mt-2 overflow-x-auto rounded-lg bg-bg p-3 font-mono text-xs text-muted">
                    {JSON.stringify(d, null, 2)}
                  </pre>
                </details>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
