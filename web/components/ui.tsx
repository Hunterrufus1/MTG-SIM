"use client";

import Link from "next/link";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, type User } from "@/lib/api";

type Session = { user: User | null; loading: boolean; refresh: () => Promise<void> };
const SessionContext = createContext<Session>({ user: null, loading: true, refresh: async () => {} });

export function SessionProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const refresh = useCallback(async () => {
    try {
      setUser(await api<User>("/auth/me"));
    } catch {
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => {
    refresh();
  }, [refresh]);
  return <SessionContext.Provider value={{ user, loading, refresh }}>{children}</SessionContext.Provider>;
}

export const useSession = () => useContext(SessionContext);

/** Shows children only when signed in; otherwise a prompt to sign in. */
export function RequireUser({ children }: { children: ReactNode }) {
  const { user, loading } = useSession();
  if (loading) return <p className="text-muted">Loading…</p>;
  if (!user)
    return (
      <Card>
        <p className="mb-3">Sign in to save decks and start runs.</p>
        <ButtonLink href="/signin">Sign in</ButtonLink>
      </Card>
    );
  return <>{children}</>;
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <section className={`rounded-lg border border-line bg-surface p-4 sm:p-5 ${className}`}>{children}</section>;
}

const btn =
  "inline-flex min-h-[44px] items-center justify-center gap-2 rounded-md px-4 text-sm font-medium transition disabled:opacity-50";

export function Button({
  children,
  variant = "primary",
  className = "",
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "danger" }) {
  const look =
    variant === "primary"
      ? "bg-accent text-accent-ink hover:opacity-90"
      : variant === "danger"
        ? "border border-critical text-critical hover:bg-surface-2"
        : "border border-line bg-surface text-ink hover:bg-surface-2";
  return (
    <button className={`${btn} ${look} ${className}`} {...props}>
      {children}
    </button>
  );
}

export function ButtonLink({
  href,
  children,
  variant = "primary",
}: {
  href: string;
  children: ReactNode;
  variant?: "primary" | "secondary";
}) {
  const look =
    variant === "primary"
      ? "bg-accent text-accent-ink hover:opacity-90"
      : "border border-line bg-surface text-ink hover:bg-surface-2";
  return (
    <Link href={href} className={`${btn} ${look}`}>
      {children}
    </Link>
  );
}

export function ErrorNote({ error }: { error: unknown }) {
  if (!error) return null;
  let text = error instanceof Error ? error.message : String(error);
  let items: string[] = [];
  if (error instanceof ApiError && typeof error.detail === "object" && error.detail) {
    const d = error.detail as { message?: string; decks?: { deck: string; errors: string[] }[] };
    text = d.message ?? text;
    items = (d.decks ?? []).flatMap((x) => x.errors.map((e) => `${x.deck}: ${e}`));
  }
  return (
    <div role="alert" className="rounded-md border border-critical px-3 py-2 text-sm text-critical">
      <p>{text}</p>
      {items.length > 0 && (
        <ul className="mt-1 list-disc pl-5">
          {items.slice(0, 20).map((i) => (
            <li key={i}>{i}</li>
          ))}
          {items.length > 20 && <li>…and {items.length - 20} more</li>}
        </ul>
      )}
    </div>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="mb-1 block text-sm font-medium">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-muted">{hint}</span>}
    </label>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const tone: Record<string, string> = {
    queued: "border-line text-ink-2",
    running: "border-accent text-accent",
    cancelling: "border-line text-ink-2",
    cancelled: "border-line text-muted",
    finished: "border-good text-good",
    failed: "border-critical text-critical",
  };
  const icon: Record<string, string> = {
    queued: "○",
    running: "◐",
    cancelling: "◌",
    cancelled: "–",
    finished: "✓",
    failed: "✕",
  };
  return (
    <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs ${tone[status] ?? ""}`}>
      <span aria-hidden>{icon[status]}</span>
      {status}
    </span>
  );
}

export function PageTitle({ children, sub }: { children: ReactNode; sub?: ReactNode }) {
  return (
    <header className="mb-5">
      <h1 className="text-2xl font-semibold tracking-tight">{children}</h1>
      {sub && <p className="mt-1 text-ink-2">{sub}</p>}
    </header>
  );
}
