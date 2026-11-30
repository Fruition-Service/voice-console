import type { ReactNode } from "react";

export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(" ");
}

export function Eyebrow({ children }: { children: ReactNode }) {
  return <p className="text-[11px] uppercase tracking-[0.14em] text-muted">{children}</p>;
}

export function PageHeader({
  eyebrow,
  title,
  accent,
  meta,
  actions,
}: {
  eyebrow: string;
  title: string;
  accent?: string;
  meta?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div>
        <Eyebrow>{eyebrow}</Eyebrow>
        <h1 className="mt-1 text-2xl font-bold text-ink">
          {title} {accent && <em className="font-bold text-accent-ink">{accent}</em>}
        </h1>
        {meta && <p className="mt-1 text-sm text-muted">{meta}</p>}
      </div>
      {actions}
    </div>
  );
}

export function Card({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cx("rounded-xl bg-surface p-5", className)}>{children}</div>;
}

export function Stat({
  value,
  label,
  tone = "ink",
}: {
  value: ReactNode;
  label: string;
  tone?: "ink" | "accent" | "delivery" | "danger" | "external";
}) {
  const color = {
    ink: "text-ink",
    accent: "text-accent-ink",
    delivery: "text-delivery",
    danger: "text-danger",
    external: "text-external",
  }[tone];
  return (
    <div className="rounded-xl bg-surface px-5 py-4">
      <div className={cx("text-3xl font-bold tabular-nums", color)}>{value}</div>
      <div className="mt-1 text-xs text-muted">{label}</div>
    </div>
  );
}

export function Badge({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: "neutral" | "accent" | "delivery" | "danger" | "external";
}) {
  const style = {
    neutral: "bg-surface-3 text-muted",
    accent: "bg-accent-soft text-accent-ink",
    delivery: "bg-delivery-soft text-delivery",
    danger: "bg-danger-soft text-danger",
    external: "bg-external-soft text-external",
  }[tone];
  return (
    <span className={cx("inline-flex items-center rounded-md px-2 py-0.5 text-xs", style)}>
      {children}
    </span>
  );
}

export function Button({
  children,
  variant = "primary",
  className,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "ghost" }) {
  return (
    <button
      {...props}
      className={cx(
        "inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold transition disabled:cursor-not-allowed disabled:opacity-50",
        variant === "primary"
          ? "bg-accent text-white hover:bg-accent-hover"
          : "bg-surface-2 text-ink hover:bg-surface-3",
        className,
      )}
    >
      {children}
    </button>
  );
}

export function NotBuilt({ title, needs }: { title: string; needs: string[] }) {
  return (
    <Card className="max-w-2xl">
      <Badge tone="external">Not built yet</Badge>
      <h2 className="mt-3 text-lg font-bold">{title}</h2>
      <p className="mt-2 text-sm text-muted">This page goes live when its backend lands:</p>
      <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-ink">
        {needs.map((n) => (
          <li key={n}>{n}</li>
        ))}
      </ul>
    </Card>
  );
}

export function ErrorNote({ message }: { message: string }) {
  return <div className="rounded-lg bg-danger-soft px-4 py-3 text-sm text-danger">{message}</div>;
}
