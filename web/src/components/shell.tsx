"use client";

import Link from "next/link";
import { useParams, usePathname, useRouter } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";
import { ConsoleContext } from "@/components/console-context";
import { cx } from "@/components/ui";
import { api, type Me, type Tenant } from "@/lib/api";

const NAV = [
  { href: "overview", label: "Overview", icon: "▣" },
  { href: "leads", label: "Leads", icon: "☰" },
  { href: "qualification", label: "Qualify", icon: "◈" },
  { href: "test-call", label: "Test call", icon: "☎" },
  { href: "calls", label: "Calls", icon: "≡" },
  { href: "pack", label: "Pack", icon: "◇" },
  { href: "knowledge", label: "Knowledge", icon: "✦" },
  { href: "settings", label: "Settings", icon: "⚙" },
];

const DEBUG_KEY = "fruition.debug";

function readDebug(): boolean {
  try {
    return window.localStorage.getItem(DEBUG_KEY) === "1";
  } catch {
    return false;
  }
}

export function Shell({ children }: { children: ReactNode }) {
  const { tenant: tenantId } = useParams<{ tenant: string }>();
  const pathname = usePathname();
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [tenants, setTenants] = useState<Tenant[] | null>(null);
  // Initial render is "Loading…" on server and client alike, so reading storage here is safe.
  const [debug, setDebug] = useState(
    () => typeof window !== "undefined" && readDebug(),
  );
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([api<Me>("/auth/me"), api<Tenant[]>("/tenants")])
      .then(([m, t]) => {
        setMe(m);
        setTenants(t);
      })
      .catch((e: Error) => setError(e.message));
  }, []);

  if (error) return <div className="p-10 text-danger">{error}</div>;
  if (!me || !tenants) return <div className="p-10 text-muted">Loading…</div>;

  const tenant = tenants.find((t) => t.tenant_id === tenantId);
  if (!tenant) {
    return (
      <div className="p-10 text-danger">No access to tenant “{tenantId}”.</div>
    );
  }
  const isAdmin = me.role === "admin";
  const debugOn = isAdmin && debug;
  const section = pathname.split("/")[3] ?? "overview";

  function toggleDebug() {
    const next = !debug;
    setDebug(next);
    try {
      window.localStorage.setItem(DEBUG_KEY, next ? "1" : "0");
    } catch {
      /* private mode: keep in memory only */
    }
  }

  async function logout() {
    await api("/auth/logout", { method: "POST" });
    router.replace("/login");
  }

  return (
    <ConsoleContext.Provider value={{ me, tenants, tenant, debug: debugOn }}>
      <div className="flex min-h-screen">
        <aside className="sticky top-0 flex h-screen w-60 shrink-0 flex-col bg-surface px-4 py-6">
          <Link href={`/t/${tenant.tenant_id}/overview`} className="px-2">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/logo-fruition-white.svg"
              alt="Fruition"
              className="h-6 w-auto"
            />
          </Link>
          <p className="mt-2 px-2 text-[11px] uppercase tracking-[0.14em] text-faint">
            Voice console
          </p>

          <nav className="mt-8 flex flex-col gap-1">
            {NAV.map((item) => (
              <Link
                key={item.href}
                href={`/t/${tenant.tenant_id}/${item.href}`}
                className={cx(
                  "flex items-center gap-3 rounded-lg px-3 py-2 text-sm transition",
                  section === item.href
                    ? "bg-accent-soft font-semibold text-accent-ink"
                    : "text-muted hover:bg-surface-2 hover:text-ink",
                )}
              >
                <span className="w-4 text-center">{item.icon}</span>
                {item.label}
              </Link>
            ))}
          </nav>

          <div className="mt-auto flex flex-col gap-3 px-2">
            {isAdmin && (
              <button
                onClick={toggleDebug}
                className="flex items-center justify-between rounded-lg bg-surface-2 px-3 py-2 text-xs text-muted hover:text-ink"
                title="Show raw codes, payloads and latencies. Off = what the client sees."
              >
                Debug view
                <span
                  className={cx(
                    "h-2.5 w-2.5 rounded-full",
                    debug ? "bg-delivery" : "bg-surface-3",
                  )}
                />
              </button>
            )}
            <div className="text-xs">
              <div className="text-ink">{me.name}</div>
              <div className="text-faint">
                {me.email} · {me.role}
              </div>
              <button
                onClick={logout}
                className="mt-2 text-accent-ink hover:underline"
              >
                Sign out
              </button>
            </div>
          </div>
        </aside>

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="flex items-center justify-between bg-bg px-10 pb-2 pt-6">
            <select
              value={tenant.tenant_id}
              onChange={(e) => router.push(`/t/${e.target.value}/${section}`)}
              className="rounded-lg bg-surface px-3 py-2 text-sm font-semibold text-ink outline-none"
              aria-label="Client"
            >
              {tenants.map((t) => (
                <option key={t.tenant_id} value={t.tenant_id}>
                  {t.display_name}
                  {t.lifecycle === "demo" ? " · demo" : ""}
                </option>
              ))}
            </select>
            {tenant.lifecycle === "demo" ? (
              <span className="ml-3 rounded-md bg-external-soft px-2 py-1 text-xs text-external">
                Demo tenant · browser test calls only, never dialled
              </span>
            ) : (
              <span className="ml-3 rounded-md bg-delivery-soft px-2 py-1 text-xs text-delivery">
                Active tenant
              </span>
            )}
            <div className="ml-auto text-xs text-muted">
              pack <span className="font-mono text-ink">{tenant.packs[0]}</span>
              {debugOn && <span className="ml-3 text-external">debug on</span>}
            </div>
          </header>
          <main className="px-10 py-6">{children}</main>
        </div>
      </div>
    </ConsoleContext.Provider>
  );
}
