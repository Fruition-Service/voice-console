"use client";

import { useEffect, useState } from "react";
import { useConsole } from "@/components/console-context";
import { Badge, Card, ErrorNote, Eyebrow, PageHeader } from "@/components/ui";
import { api, type MarketProfile } from "@/lib/api";

type Transfer =
  | { type: "connect_queue"; queue: string }
  | { type: "connect_quick_connect"; quick_connect: string }
  | { type: "phone"; phone_e164: string };

type Salesperson = {
  id: string;
  name: string;
  timezone: string;
  transfer: Transfer | null;
  booking: { provider: string; event_type: string } | null;
};

function transferText(t: Transfer | null): string {
  if (!t) return "no live transfer";
  if (t.type === "connect_queue") return `Amazon Connect queue · ${t.queue}`;
  if (t.type === "connect_quick_connect")
    return `Connect quick connect · ${t.quick_connect}`;
  return `phone · ${t.phone_e164}`;
}

function hours(w: { start: number; end: number } | null | undefined): string {
  return w ? `${w.start}:00–${w.end}:00` : "no calls";
}

const STATUS_TONE = {
  approved: "delivery",
  draft: "external",
  blocked: "danger",
  missing: "danger",
} as const;

type TenantConfig = {
  tenant_id: string;
  display_name: string;
  lifecycle: "active" | "demo";
  markets: string[];
  salespeople: Salesperson[];
  lead_policy: {
    require_source: boolean;
    sources: Record<string, { label: string; basis: string }>;
  };
  default_country: string;
  packs: string[];
  dynamic_variables: Record<string, string>;
  connectors: Record<
    string,
    {
      type: string;
      mapping: Record<string, string | Record<string, string> | null>;
      outcome_columns: Record<string, string>;
    }
  >;
};

export default function SettingsPage() {
  const { tenant, me } = useConsole();
  const [cfg, setCfg] = useState<TenantConfig | null>(null);
  const [markets, setMarkets] = useState<MarketProfile[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<TenantConfig>(`/tenants/${tenant.tenant_id}`)
      .then(setCfg)
      .catch((e: Error) => setError(e.message));
    api<MarketProfile[]>(`/tenants/${tenant.tenant_id}/markets`)
      .then(setMarkets)
      .catch(() => setMarkets([]));
  }, [tenant.tenant_id]);

  if (error) return <ErrorNote message={error} />;
  if (!cfg) return <p className="text-muted">Loading…</p>;
  const crm = cfg.connectors.crm;

  const mappingRows: [string, string][] = crm
    ? Object.entries(crm.mapping).flatMap(([field, col]) =>
        col === null
          ? []
          : typeof col === "string"
            ? [[field, col] as [string, string]]
            : Object.entries(col).map(
                ([k, v]) => [`attributes.${k}`, v] as [string, string],
              ),
      )
    : [];

  return (
    <>
      <PageHeader
        eyebrow="Client settings · read only"
        title={cfg.display_name}
        meta={`${cfg.tenant_id} · default country ${cfg.default_country} · changes go through tenants/${cfg.tenant_id}/tenant.yaml`}
      />
      <div className="mb-3 grid gap-3 md:grid-cols-3">
        <Card>
          <Eyebrow>Tenancy</Eyebrow>
          <div className="mt-3 flex items-center gap-2">
            {cfg.lifecycle === "demo" ? (
              <Badge tone="external">Demo</Badge>
            ) : (
              <Badge tone="delivery">Active</Badge>
            )}
            <span className="text-sm text-muted">
              {cfg.lifecycle === "demo"
                ? "Browser test calls only. Never dialled."
                : "Can be dialled once a market is approved and telephony is live."}
            </span>
          </div>
        </Card>
        <Card className="md:col-span-2">
          <Eyebrow>Salespeople · who qualified prospects go to</Eyebrow>
          {cfg.salespeople.length === 0 ? (
            <p className="mt-3 text-sm text-muted">
              None. Qualified calls end with a follow-up.
            </p>
          ) : (
            <ul className="mt-3 space-y-2 text-sm">
              {cfg.salespeople.map((p) => (
                <li key={p.id}>
                  <span className="font-semibold">{p.name}</span>{" "}
                  <span className="text-faint">· {p.timezone}</span>
                  <div className="text-xs text-muted">
                    Transfer: {transferText(p.transfer)} · Booking:{" "}
                    {p.booking
                      ? `${p.booking.provider} · ${p.booking.event_type}`
                      : "none"}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Card className="mb-3">
        <Eyebrow>Markets this client may call · compliance as data</Eyebrow>
        {markets.length === 0 ? (
          <p className="mt-3 text-sm text-muted">
            No markets. This client cannot be dialled.
          </p>
        ) : (
          <table className="mt-3 w-full text-sm">
            <thead className="text-left text-xs text-muted">
              <tr>
                <th className="py-1 font-normal">Market</th>
                <th className="py-1 font-normal">Status</th>
                <th className="py-1 font-normal">Weekdays</th>
                <th className="py-1 font-normal">Saturday</th>
                <th className="py-1 font-normal">Sunday</th>
                <th className="py-1 font-normal">Do Not Call</th>
                <th className="py-1 font-normal">AI consent needed</th>
              </tr>
            </thead>
            <tbody>
              {markets.map((m) => (
                <tr key={m.code} className="odd:bg-surface-2">
                  <td className="px-2 py-1.5">
                    <span className="font-semibold">{m.code}</span>{" "}
                    <span className="text-faint">{m.name}</span>
                  </td>
                  <td className="px-2 py-1.5">
                    <Badge tone={STATUS_TONE[m.status]}>{m.status}</Badge>
                  </td>
                  <td className="px-2 py-1.5">
                    {hours(m.calling_hours?.weekdays)}
                  </td>
                  <td className="px-2 py-1.5">
                    {hours(m.calling_hours?.saturday)}
                  </td>
                  <td className="px-2 py-1.5">
                    {hours(m.calling_hours?.sunday)}
                  </td>
                  <td className="px-2 py-1.5 font-mono text-xs">
                    {(m.dnc_registers ?? []).join(", ") || "—"}
                  </td>
                  <td className="px-2 py-1.5">
                    {m.consent_required_for_ai_calls ? "yes" : "no"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <p className="mt-2 text-xs text-muted">
          Only approved markets can be dialled. Times are the prospect&apos;s
          local time. Profiles live in markets/&lt;CODE&gt;.yaml and change
          through review.
        </p>
      </Card>

      {Object.keys(cfg.lead_policy.sources).length > 0 && (
        <Card className="mb-3">
          <Eyebrow>
            Lead sources ·{" "}
            {cfg.lead_policy.require_source
              ? "required: leads without a known source are rejected"
              : "optional"}
          </Eyebrow>
          <div className="mt-3 flex flex-wrap gap-2">
            {Object.entries(cfg.lead_policy.sources).map(([id, src]) => (
              <Badge key={id}>
                {src.label} · <span className="ml-1 font-mono">{id}</span> ·{" "}
                {src.basis.replaceAll("_", " ")}
              </Badge>
            ))}
          </div>
        </Card>
      )}

      <div className="grid gap-3 md:grid-cols-2">
        <Card>
          <Eyebrow>Lead source · {crm?.type ?? "none"}</Eyebrow>
          <table className="mt-3 w-full text-sm">
            <thead className="text-left text-xs text-muted">
              <tr>
                <th className="py-1 font-normal">Field</th>
                <th className="py-1 font-normal">Column in the client file</th>
              </tr>
            </thead>
            <tbody>
              {mappingRows.map(([f, c]) => (
                <tr key={f} className="odd:bg-surface-2">
                  <td className="px-2 py-1.5 font-mono text-xs text-muted">
                    {f}
                  </td>
                  <td className="px-2 py-1.5">{c}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
        <div className="flex flex-col gap-3">
          <Card>
            <Eyebrow>Results written back</Eyebrow>
            <ul className="mt-3 space-y-1 text-sm">
              {Object.entries(crm?.outcome_columns ?? {}).map(([k, v]) => (
                <li key={k}>
                  <span className="font-mono text-xs text-muted">{k}</span> →{" "}
                  {v}
                </li>
              ))}
            </ul>
          </Card>
          <Card>
            <Eyebrow>Agent variables</Eyebrow>
            <ul className="mt-3 space-y-1 text-sm">
              {Object.entries(cfg.dynamic_variables).map(([k, v]) => (
                <li key={k}>
                  <span className="font-mono text-xs text-muted">{`{{${k}}}`}</span>{" "}
                  = {v}
                </li>
              ))}
            </ul>
          </Card>
          <Card>
            <Eyebrow>You</Eyebrow>
            <p className="mt-2 text-sm">
              {me.name} · {me.role}
            </p>
            <p className="mt-1 text-xs text-muted">
              Users are managed from the terminal: make user-create
            </p>
          </Card>
        </div>
      </div>
    </>
  );
}
