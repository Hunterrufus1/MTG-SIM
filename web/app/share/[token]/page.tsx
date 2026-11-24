"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, type Report, type Run } from "@/lib/api";
import { ReportView } from "@/components/report";
import { ErrorNote, PageTitle } from "@/components/ui";
import { GameList } from "@/components/games";

export default function SharedReport() {
  const { token } = useParams<{ token: string }>();
  const [data, setData] = useState<{ run: Run; stats: Report } | null>(null);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    api<{ run: Run; stats: Report }>(`/share/${token}`).then(setData).catch(setError);
  }, [token]);
  if (error) return <ErrorNote error={error} />;
  if (!data) return <p className="text-muted">Loading…</p>;
  const { run, stats } = data;
  return (
    <div className="space-y-5">
      <PageTitle sub={`${run.game_count.toLocaleString()} games · ${run.rules.preset} rules · shared read-only`}>
        {run.decks.map((d) => d.name).join(" vs ")}
      </PageTitle>
      <ReportView rep={stats} />
      <GameList apiBase={`/share/${token}`} linkBase={`/share/${token}`} decks={run.decks} />
    </div>
  );
}
