"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { planText } from "@/lib/archetypes";
import { api, type Report, type Run } from "@/lib/api";
import { ReportView } from "@/components/report";
import { GameList } from "@/components/games";
import { Button, ButtonLink, Card, ErrorNote, PageTitle, StatusBadge } from "@/components/ui";
import { links } from "@/lib/links";

const ACTIVE = new Set(["queued", "running", "cancelling"]);
const CANCEL_WAIT_MS = 5000;

type Activity = { status: Run["status"]; playing: number; seconds_since_action: number | null };

function RunPage({ id }: { id: string }) {
  const [run, setRun] = useState<Run | null>(null);
  const [rep, setRep] = useState<Report | null>(null);
  const [error, setError] = useState<unknown>(null); // from cancel
  const [pollError, setPollError] = useState<unknown>(null); // from loading; cleared by the next good poll
  const [cancelStep, setCancelStep] = useState<null | "checking" | { playing: number; ago: number }>(null);

  const load = useCallback(async () => {
    try {
      const r = await api<Run>(`/runs/${id}`);
      setRun(r);
      if (r.games_done > 0 || !ACTIVE.has(r.status)) {
        const s = await api<{ stats: Report }>(`/runs/${id}/stats`);
        setRep(s.stats);
      }
      setPollError(null);
    } catch (e) {
      setPollError(e);
    }
  }, [id]);

  useEffect(() => {
    load();
  }, [load]);
  useEffect(() => {
    if (!run || !ACTIVE.has(run.status)) return;
    const t = setInterval(load, run.game_count >= 1000 ? 15000 : 5000);
    return () => clearInterval(t);
  }, [run, load]);

  async function stopRun() {
    setCancelStep(null);
    try {
      setRun(await api<Run>(`/runs/${id}/cancel`, { method: "POST" }));
    } catch (e) {
      setError(e);
    }
  }

  // A cancel press waits a few seconds first. If the games acted during the wait, the user confirms.
  async function cancel() {
    if (run?.status === "queued") return stopRun(); // nothing is playing yet
    setCancelStep("checking");
    const started = performance.now();
    try {
      await new Promise((done) => setTimeout(done, CANCEL_WAIT_MS));
      const a = await api<Activity>(`/runs/${id}/activity`);
      const waited = (performance.now() - started) / 1000;
      if (!ACTIVE.has(a.status) || a.status === "cancelling") {
        setCancelStep(null); // it finished or was cancelled meanwhile
        await load();
      } else if (a.seconds_since_action !== null && a.seconds_since_action < waited) {
        setCancelStep({ playing: a.playing, ago: a.seconds_since_action });
      } else {
        await stopRun();
      }
    } catch (e) {
      setCancelStep(null);
      setError(e);
    }
  }

  if (!run) return pollError ? <ErrorNote error={pollError} /> : <p className="text-muted">Loading…</p>;
  const done = run.games_done + run.games_failed;
  const progress = run.game_count ? done / run.game_count : 0;
  return (
    <div className="space-y-5">
      <PageTitle
        sub={
          <>
            {run.decks.map((d) => d.name).join(" vs ")} · {run.game_count.toLocaleString()} games · {run.rules.preset}{" "}
            rules
          </>
        }
      >
        Run #{run.id} <StatusBadge status={run.status} />
      </PageTitle>

      {run.decks.some((d) => d.plan) && (
        <p className="text-sm text-ink-2">
          Deck types:{" "}
          {run.decks
            .filter((d) => d.plan)
            .map((d) => `${d.name}: ${planText(d.plan)}`)
            .join(" · ")}
        </p>
      )}
      {run.uses_hints && (
        <p className="text-sm text-ink-2">
          Played with your deck hints:{" "}
          {run.decks
            .filter((d) => d.archetype_override || d.hints)
            .map((d) => d.name)
            .join(", ")}
        </p>
      )}

      {!ACTIVE.has(run.status) && run.games_per_hour ? (
        <p className="text-sm text-ink-2 tabular">
          Played {Math.round(run.games_per_hour).toLocaleString()} games per hour. To compare settings such as games at
          once, compare this number rather than the seconds per game.
        </p>
      ) : null}
      {ACTIVE.has(run.status) && (
        <Card className="space-y-3">
          <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
            <span>
              {run.status === "queued"
                ? `Waiting in the queue${run.queue_position ? ` (${run.queue_position} ahead)` : ""}`
                : run.status === "cancelling"
                  ? "Stopping the games in progress…"
                  : "Playing games"}
            </span>
            <span className="tabular text-ink-2">
              {done.toLocaleString()} / {run.game_count.toLocaleString()}
              {run.games_failed > 0 && ` (${run.games_failed} failed)`}
            </span>
          </div>
          <div
            className="h-2 overflow-hidden rounded-full bg-surface-2"
            role="progressbar"
            aria-valuemin={0}
            aria-valuemax={run.game_count}
            aria-valuenow={done}
          >
            <div className="h-full bg-accent transition-all" style={{ width: `${100 * progress}%` }} />
          </div>
          {run.status === "running" && run.games_per_hour ? (
            <p className="text-sm tabular">
              {Math.round(run.games_per_hour).toLocaleString()} games per hour
              {done < run.game_count && ` · about ${timeLeft((run.game_count - done) / run.games_per_hour)} left`}
            </p>
          ) : null}
          <p className="text-sm text-ink-2">
            You can leave this page; the run keeps playing while the app is open.
            {run.notify ? " You'll get a notification when it finishes." : ""} If you close the app, the run picks up
            where it left off next time you open it.
          </p>
          <div className="flex flex-wrap gap-3">
            {run.status !== "cancelling" && (
              <ButtonLink href={links.live(run.id)} variant="secondary">
                {run.game_count === 1 ? "Watch the game" : "Watch a game live"}
              </ButtonLink>
            )}
            {run.status !== "cancelling" && cancelStep === null && (
              <Button variant="danger" onClick={cancel}>
                Cancel run
              </Button>
            )}
            {cancelStep === "checking" && (
              <Button variant="danger" disabled aria-live="polite">
                Checking whether games are still playing…
              </Button>
            )}
          </div>
          {cancelStep !== null && cancelStep !== "checking" && run.status !== "cancelling" && (
            <div className="space-y-3 rounded-md border border-critical p-3" role="alertdialog" aria-live="assertive">
              <p className="text-sm">
                {cancelStep.playing === 1 ? "A game is" : `${cancelStep.playing} games are`} still being played (the
                last action was {cancelStep.ago < 1 ? "under a second" : `${Math.round(cancelStep.ago)} s`} ago). Cancel
                anyway? The games in progress are stopped and not counted.
              </p>
              <div className="flex flex-wrap gap-3">
                <Button variant="danger" onClick={stopRun}>
                  Yes, cancel the run
                </Button>
                <Button variant="secondary" onClick={() => setCancelStep(null)}>
                  Keep running
                </Button>
              </div>
            </div>
          )}
        </Card>
      )}

      {run.status === "failed" && <ErrorNote error={run.error ?? "The run failed."} />}
      <ErrorNote error={error ?? pollError} />

      {rep && <ReportView rep={rep} />}

      {done > 0 && <GameList runId={id} decks={run.decks} />}

      <p className="text-xs text-muted">
        Seed {run.seed} · AI {run.ai_version}
        {run.look_ahead ? " (deep AI, look-ahead on)" : ""} · engine {run.engine_version ?? "–"} · life{" "}
        {run.rules.starting_life}, commander damage {run.rules.commander_damage || "off"}, turn cap{" "}
        {run.rules.turn_cap || "none"}
      </p>
    </div>
  );
}

function Inner() {
  const id = useSearchParams().get("id") ?? "";
  return <RunPage key={id} id={id} />;
}

export default function Page() {
  return (
    <Suspense>
      <Inner />
    </Suspense>
  );
}

/** "40 min" or "2 h 15 min" for a number of hours. */
function timeLeft(hours: number): string {
  const minutes = Math.max(1, Math.round(hours * 60));
  if (minutes < 60) return `${minutes} min`;
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  return m ? `${h} h ${m} min` : `${h} h`;
}
