"use client";

import { useEffect, useState } from "react";
import { useConsole } from "@/components/console-context";
import { Badge, Card, ErrorNote, Eyebrow, PageHeader } from "@/components/ui";
import { api, type PackView, type Rule } from "@/lib/api";
import { reasonLabel, slotLabel } from "@/lib/labels";

const PATH_LABEL: Record<string, string> = {
  transfer: "live transfer",
  book_meeting: "book a meeting",
  follow_up: "follow-up",
};

function pathLabel(p: string): string {
  return PATH_LABEL[p] ?? p;
}

function ruleText(r: Rule): string {
  const v = r.value;
  switch (r.op) {
    case "is_true":
      return "must be yes";
    case "gte":
      return `at least ${Number(v).toLocaleString("en-AU")}`;
    case "lte":
      return `at most ${Number(v).toLocaleString("en-AU")}`;
    case "in":
      return `one of ${(v as string[]).join(", ")}`;
    default:
      return `equals ${String(v)}`;
  }
}

export default function PackPage() {
  const { tenant, debug } = useConsole();
  const packId = tenant.packs[0];
  const [view, setView] = useState<PackView | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<PackView>(`/tenants/${tenant.tenant_id}/packs/${packId}`)
      .then(setView)
      .catch((e: Error) => setError(e.message));
  }, [tenant.tenant_id, packId]);

  if (error) return <ErrorNote message={error} />;
  if (!view) return <p className="text-muted">Loading…</p>;
  const { pack, rules } = view;
  const ruleBySlot = new Map(rules.rules.map((r) => [r.slot, r]));

  return (
    <>
      <PageHeader
        eyebrow="Pack · read only"
        title={pack.persona.agent_name}
        accent={pack.meta.industry.replaceAll("_", " ")}
        meta={`${pack.meta.id} · version ${pack.meta.version} · ${pack.flow.length} steps · edits go through reviewed files in git`}
      />

      <Eyebrow>Flow</Eyebrow>
      <div className="mt-3 grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {pack.flow.map((s, i) => {
          const rule = s.slot ? ruleBySlot.get(s.slot) : undefined;
          return (
            <Card key={s.id}>
              <div className="flex items-baseline gap-3">
                <span className="text-3xl font-bold text-accent-ink tabular-nums">
                  {String(i + 1).padStart(2, "0")}
                </span>
                <span className="font-semibold">{slotLabel(s.id)}</span>
              </div>
              <p className="mt-2 text-sm text-muted">{s.ask}</p>
              <div className="mt-3 flex flex-wrap gap-2">
                {s.slot && (
                  <Badge>{debug ? s.slot : (s.slot_type ?? "")}</Badge>
                )}
                {rule && (
                  <Badge tone="external">
                    {ruleText(rule)}
                    {rule.educate_attempts > 0 &&
                      ` · explain ${rule.educate_attempts}×`}
                  </Badge>
                )}
                {rule && (
                  <Badge tone="danger">
                    else {reasonLabel(rule.reason_code, debug)}
                  </Badge>
                )}
                {s.next === null && (
                  <Badge tone="delivery">
                    then {pack.on_qualified.map(pathLabel).join(" → ")}
                  </Badge>
                )}
              </div>
            </Card>
          );
        })}
      </div>

      <Card className="mt-3">
        <Eyebrow>When someone qualifies</Eyebrow>
        <ol className="mt-3 flex flex-wrap items-center gap-2 text-sm">
          {pack.on_qualified.map((p, i) => (
            <li key={p} className="flex items-center gap-2">
              {i > 0 && <span className="text-faint">if not →</span>}
              <Badge tone="delivery">
                {i + 1}. {pathLabel(p)}
              </Badge>
            </li>
          ))}
        </ol>
        <p className="mt-2 text-xs text-muted">
          Hand-over goes to {pack.persona.handoff_role}. A CRM record is written
          for every call, whatever the outcome.
        </p>
      </Card>

      {rules.computed.length > 0 && (
        <Card className="mt-3">
          <Eyebrow>Computed</Eyebrow>
          {rules.computed.map((c) => (
            <p key={c.id} className="mt-2 text-sm">
              <span className="font-semibold">{slotLabel(c.id)}</span> ={" "}
              {c.percent}% of {slotLabel(c.of_slot).toLowerCase()}, minimum $
              {c.floor.toLocaleString("en-AU")}
            </p>
          ))}
        </Card>
      )}

      {rules.lead_rules.length > 0 && (
        <Card className="mt-3">
          <Eyebrow>Checked at import</Eyebrow>
          {rules.lead_rules.map((r) => (
            <p key={r.id} className="mt-2 text-sm">
              <span className="font-semibold">{slotLabel(r.slot)}</span>{" "}
              {ruleText(r)} · else {reasonLabel(r.reason_code, debug)}
            </p>
          ))}
        </Card>
      )}

      <div className="mt-10">
        <Eyebrow>Spoken word for word</Eyebrow>
      </div>
      <div className="mt-3 grid gap-3 md:grid-cols-2">
        {(
          [
            ["Opening", pack.lines.first_message],
            ["Transfer", pack.lines.transfer],
            ...(pack.lines.book_meeting
              ? [
                  ["Offer a meeting", pack.lines.book_meeting] as [
                    string,
                    string,
                  ],
                ]
              : []),
            ["Do not call", pack.lines.dnc],
            ["Wrong person", pack.lines.wrong_person],
            ["Fallback", pack.lines.fallback],
            ...Object.entries(pack.lines.close).map(
              ([k, v]) =>
                [`Close · ${reasonLabel(k, debug)}`, v] as [string, string],
            ),
          ] as [string, string][]
        ).map(([label, text]) => (
          <Card key={label}>
            <p className="text-xs text-muted">{label}</p>
            <p className="mt-2 text-sm leading-relaxed">“{text}”</p>
          </Card>
        ))}
      </div>

      <div className="mt-10">
        <Eyebrow>Approved objection answers</Eyebrow>
      </div>
      <div className="mt-3 overflow-hidden rounded-xl bg-surface">
        {Object.entries(pack.lines.objections).map(([cat, text]) => (
          <div
            key={cat}
            className="grid grid-cols-[200px_1fr] gap-4 px-5 py-3 odd:bg-surface-2"
          >
            <span className="text-sm font-semibold">
              {debug ? cat : slotLabel(cat)}
            </span>
            <span className="text-sm text-muted">“{text}”</span>
          </div>
        ))}
      </div>

      {Object.keys(pack.lines.lead_sources).length > 0 && (
        <>
          <div className="mt-10">
            <Eyebrow>
              “How did you get my number?” · answered by lead source
            </Eyebrow>
          </div>
          <div className="mt-3 overflow-hidden rounded-xl bg-surface">
            {Object.entries(pack.lines.lead_sources).map(([src, text]) => (
              <div
                key={src}
                className="grid grid-cols-[200px_1fr] gap-4 px-5 py-3 odd:bg-surface-2"
              >
                <span className="font-mono text-xs">{src}</span>
                <span className="text-sm text-muted">“{text}”</span>
              </div>
            ))}
          </div>
        </>
      )}

      <div className="mt-10">
        <Eyebrow>Objection categories · {pack.classifier.context}</Eyebrow>
      </div>
      <div className="mt-3 grid gap-3 md:grid-cols-2 xl:grid-cols-3">
        {pack.classifier.categories.map((c) => (
          <Card key={c.id}>
            <div className="flex items-center justify-between gap-2">
              <span className="text-sm font-semibold">
                {debug ? c.id : slotLabel(c.id)}
              </span>
              {pack.lines.objections[c.id] ? (
                <Badge tone="delivery">approved answer</Badge>
              ) : (
                <Badge>no answer</Badge>
              )}
            </div>
            {c.description && (
              <p className="mt-1 text-xs text-muted">{c.description}</p>
            )}
            <p className="mt-2 text-xs text-faint">
              {c.phrases.slice(0, 4).join(" · ")}
            </p>
          </Card>
        ))}
      </div>
      <p className="mt-2 text-xs text-muted">
        “Stop calling” and “wrong person” are built in for every client and
        always checked first.
      </p>

      <div className="mt-10 grid gap-3 md:grid-cols-2">
        <Card>
          <Eyebrow>Collected on every call</Eyebrow>
          <ul className="mt-3 space-y-1.5 text-sm">
            {pack.data_collection.map((d) => (
              <li key={d.id}>
                <span className="font-semibold">
                  {debug ? d.id : slotLabel(d.id)}
                </span>{" "}
                <span className="text-faint">· {d.type}</span>
              </li>
            ))}
          </ul>
        </Card>
        <Card>
          <Eyebrow>Graded after every call</Eyebrow>
          <ul className="mt-3 space-y-2 text-sm">
            {Object.entries(pack.eval_criteria).map(([k, v]) => (
              <li key={k}>
                <span className="font-semibold">{slotLabel(k)}</span>
                <p className="text-muted">{v}</p>
              </li>
            ))}
          </ul>
        </Card>
      </div>

      {debug && (
        <Card className="mt-3">
          <Eyebrow>Persona (debug)</Eyebrow>
          <p className="mt-2 font-mono text-xs text-muted">
            voice {pack.persona.voice_id} · llm {pack.persona.llm_model} ·
            temperature {pack.persona.temperature}
          </p>
        </Card>
      )}
    </>
  );
}
