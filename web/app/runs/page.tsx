"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, type Run } from "@/lib/api";
import { Button, ButtonLink, Card, ErrorNote, PageTitle, RequireUser, StatusBadge } from "@/components/ui";

function RunList() {
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<number | null>(null);
  const load = useCallback(
    () =>
      api<Run[]>("/runs")
        .then((r) => {
          setRuns(r);
          setError(null);
        })
        .catch(setError),
    [],
  );
  useEffect(() => {
    load();
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, [load]);

  async function remove(r: Run) {
    const what = `${r.decks.map((d) => d.name).join(" vs ")} (${r.game_count.toLocaleString()} games)`;
    if (!confirm(`Delete this run? ${what}. Its report and game logs go too. This can't be undone.`)) return;
    setBusy(r.id);
    try {
      await api(`/runs/${r.id}`, { method: "DELETE" });
      setRuns((rs) => rs?.filter((x) => x.id !== r.id) ?? null);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  }

  if (!runs) return error ? <ErrorNote error={error} /> : <p className="text-muted">Loading…</p>;
  if (!runs.length)
    return (
      <Card>
        <p className="mb-3">No runs yet.</p>
        <ButtonLink href="/runs/new">Start a run</ButtonLink>
      </Card>
    );
  return (
    <Card>
      <ErrorNote error={error} />
      <ul className="divide-y divide-line">
        {runs.map((r) => (
          <li key={r.id} className="flex items-center gap-2">
            <Link
              href={`/runs/${r.id}`}
              className="flex min-w-0 flex-1 flex-wrap items-center justify-between gap-2 py-3 hover:bg-surface-2"
            >
              <span className="min-w-0">
                <span className="block font-medium">{r.decks.map((d) => d.name).join(" vs ")}</span>
                <span className="block text-xs text-ink-2">
                  {r.game_count.toLocaleString()} games · {new Date(r.created_at).toLocaleString()}
                </span>
              </span>
              <span className="flex items-center gap-3 text-sm tabular text-ink-2">
                {r.status === "running" && `${r.games_done}/${r.game_count}`}
                <StatusBadge status={r.status} />
              </span>
            </Link>
            {!["queued", "running", "cancelling"].includes(r.status) && (
              <Button
                variant="danger"
                className="shrink-0 px-3"
                onClick={() => remove(r)}
                disabled={busy === r.id}
                aria-label={`Delete run ${r.decks.map((d) => d.name).join(" vs ")}`}
              >
                Delete
              </Button>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}

export default function RunsPage() {
  return (
    <>
      <PageTitle>My runs</PageTitle>
      <RequireUser>
        <RunList />
      </RequireUser>
    </>
  );
}
