"use client";

import { useEffect, useState } from "react";
import { useConsole } from "@/components/console-context";
import { Card, ErrorNote, Eyebrow, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";

type TenantConfig = {
  tenant_id: string;
  display_name: string;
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
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<TenantConfig>(`/tenants/${tenant.tenant_id}`)
      .then(setCfg)
      .catch((e: Error) => setError(e.message));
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
            : Object.entries(col).map(([k, v]) => [`attributes.${k}`, v] as [string, string]),
      )
    : [];

  return (
    <>
      <PageHeader
        eyebrow="Client settings · read only"
        title={cfg.display_name}
        meta={`${cfg.tenant_id} · default country ${cfg.default_country} · changes go through tenants/${cfg.tenant_id}/tenant.yaml`}
      />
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
                  <td className="px-2 py-1.5 font-mono text-xs text-muted">{f}</td>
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
                  <span className="font-mono text-xs text-muted">{k}</span> → {v}
                </li>
              ))}
            </ul>
          </Card>
          <Card>
            <Eyebrow>Agent variables</Eyebrow>
            <ul className="mt-3 space-y-1 text-sm">
              {Object.entries(cfg.dynamic_variables).map(([k, v]) => (
                <li key={k}>
                  <span className="font-mono text-xs text-muted">{`{{${k}}}`}</span> = {v}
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
