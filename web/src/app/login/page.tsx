"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, Suspense, useState } from "react";
import { Button, ErrorNote } from "@/components/ui";
import { api, type Me } from "@/lib/api";

function LoginForm() {
  const router = useRouter();
  const params = useSearchParams();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api<Me>("/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password }),
      });
      const next = params.get("next");
      router.replace(next && next.startsWith("/") && next !== "/login" ? next : "/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign in failed");
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <label className="flex flex-col gap-1 text-sm">
        <span className="text-muted">Email</span>
        <input
          type="email"
          autoComplete="username"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          className="rounded-lg bg-surface-2 px-3 py-2.5 text-ink outline-none focus:ring-2 focus:ring-accent"
        />
      </label>
      <label className="flex flex-col gap-1 text-sm">
        <span className="text-muted">Password</span>
        <input
          type="password"
          autoComplete="current-password"
          required
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          className="rounded-lg bg-surface-2 px-3 py-2.5 text-ink outline-none focus:ring-2 focus:ring-accent"
        />
      </label>
      {error && <ErrorNote message={error} />}
      <Button type="submit" disabled={busy} className="mt-2 justify-center py-2.5">
        {busy ? "Signing in…" : "Sign in →"}
      </Button>
    </form>
  );
}

export default function LoginPage() {
  return (
    <main className="flex min-h-screen items-center justify-center px-4">
      <div className="w-full max-w-sm">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src="/logo-fruition-white.svg" alt="Fruition" className="h-8 w-auto" />
        <p className="mt-10 text-[11px] uppercase tracking-[0.14em] text-muted">Voice console</p>
        <h1 className="mt-1 text-2xl font-bold">
          Sign in to <em className="text-accent-ink">run and debug</em>
        </h1>
        <p className="mt-2 text-sm text-muted">Process before platform.</p>
        <div className="mt-8 rounded-xl bg-surface p-6">
          <Suspense>
            <LoginForm />
          </Suspense>
        </div>
      </div>
    </main>
  );
}
