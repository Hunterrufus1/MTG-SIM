"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Button, Card, ErrorNote, Field, PageTitle } from "@/components/ui";

export default function SignIn() {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [google, setGoogle] = useState(false);

  useEffect(() => {
    api<{ google: boolean }>("/auth/providers")
      .then((p) => setGoogle(p.google))
      .catch(() => {});
  }, []);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/auth/magic-link", { method: "POST", json: { email } });
      setSent(true);
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-md">
      <PageTitle sub="No password: we email you a link that signs you in.">Sign in</PageTitle>
      <Card className="space-y-4">
        {sent ? (
          <p role="status">
            Check <strong>{email}</strong> for a sign-in link. It works once, for 15 minutes.
          </p>
        ) : (
          <form onSubmit={submit} className="space-y-4">
            <Field label="Email">
              <input
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
            </Field>
            <ErrorNote error={error} />
            <Button type="submit" disabled={busy} className="w-full">
              {busy ? "Sending…" : "Email me a link"}
            </Button>
          </form>
        )}
        {google && (
          <>
            <div className="text-center text-xs text-muted">or</div>
            <a
              href="/api/auth/google/start"
              className="flex min-h-[44px] w-full items-center justify-center rounded-md border border-line text-sm font-medium hover:bg-surface-2"
            >
              Continue with Google
            </a>
          </>
        )}
      </Card>
    </div>
  );
}
