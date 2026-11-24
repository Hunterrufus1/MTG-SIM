"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, type Run } from "@/lib/api";
import { ButtonLink, Card, ErrorNote, PageTitle, RequireUser, StatusBadge } from "@/components/ui";

function RunList() {
  const [runs, setRuns] = useState<Run[] | null>(null);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    const load = () =>
      api<Run[]>("/runs")
        .then((r) => {
          setRuns(r);
          setError(null);
        })
        .catch(setError);
    load();
    const t = setInterval(load, 15000);
    return () => clearInterval(t);
  }, []);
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
      <ul className="divide-y divide-line">
        {runs.map((r) => (
          <li key={r.id}>
            <Link
              href={`/runs/${r.id}`}
              className="flex flex-wrap items-center justify-between gap-2 py-3 hover:bg-surface-2"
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
