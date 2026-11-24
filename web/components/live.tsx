"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Replay } from "@/components/replay";
import { ErrorNote } from "@/components/ui";

type Live = { status: string; games: number; games_done: number; playing: number[] };

/** Spectate a run: follow the game being played (a "Watch 1 game" run has just the one). ``base`` is
 * `/runs/1` or `/share/TOKEN` for the API and the links. */
export function LiveRun({ base, canShowHands }: { base: string; canShowHands: boolean }) {
  const [live, setLive] = useState<Live | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [index, setIndex] = useState<number | null>(null);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    const tick = async () => {
      try {
        const r = await api<Live>(`${base}/live`);
        if (stopped) return;
        setLive(r);
        setIndex((cur) => cur ?? (r.games === 1 ? 0 : (r.playing[0] ?? null)));
        if (!["queued", "running", "cancelling"].includes(r.status)) return;
      } catch (e) {
        if (!stopped) setError(e);
      }
      if (!stopped) timer = setTimeout(tick, 3000);
    };
    tick();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [base]);

  if (error && !live) return <ErrorNote error={error} />;
  if (!live) return <p className="text-muted">Loading…</p>;
  if (index == null) {
    const text =
      live.status === "queued"
        ? "This run is waiting in the queue behind earlier runs. The game appears here as soon as it starts."
        : ["running", "cancelling"].includes(live.status)
          ? "Waiting for the next game to start…"
          : "No game is being played in this run right now.";
    return (
      <div className="space-y-3">
        <Link href={base} className="inline-flex min-h-[44px] items-center text-sm text-accent">
          ← Back to the report
        </Link>
        <p className="text-ink-2">{text}</p>
      </div>
    );
  }
  const others = live.playing.filter((i) => i !== index);
  return (
    <div className="space-y-3">
      {live.status === "queued" && (
        <p className="rounded-md border border-line px-3 py-2 text-sm text-ink-2">
          Waiting in the queue behind earlier runs. The game starts here on its own.
        </p>
      )}
      <Replay
        key={index}
        live
        apiPath={`${base}/games/${index}/live`}
        backHref={base}
        logHref={`${base}/games/${index}`}
        canShowHands={canShowHands}
      />
      {others.length > 0 && (
        <p className="text-sm">
          Also being played now:{" "}
          {others.slice(0, 6).map((i) => (
            <button key={i} onClick={() => setIndex(i)} className="mr-2 min-h-[44px] text-accent">
              Game {i + 1}
            </button>
          ))}
        </p>
      )}
    </div>
  );
}
