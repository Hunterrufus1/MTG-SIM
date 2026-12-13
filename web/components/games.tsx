"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { links } from "@/lib/links";
import { api } from "@/lib/api";
import { Button, Card, ErrorNote } from "@/components/ui";

export const DECK_COLORS = ["var(--deck-1)", "var(--deck-2)", "var(--deck-3)", "var(--deck-4)"];

type GameSummary = {
  index: number;
  seat_order: number[];
  winner_slot: number | null;
  win_turn: number | null;
  win_type: string | null;
  end_reason: string;
};

type Line = { seat: number | null; text: string };
type Turn = { kind: "setup" | "turn"; round: number; active: number | null; life: number[] | null; lines: Line[] };
export type PlayLogData = {
  index: number;
  seats: { seat: number; slot: number; name: string }[];
  winner_slot: number | null;
  win_turn: number | null;
  end_reason: string;
  available: boolean;
  turns: Turn[];
};

const PAGE = 20;

function outcome(g: GameSummary, names: Map<number, string>) {
  if (g.end_reason === "error") return "engine error";
  if (g.winner_slot == null) return `draw (${g.end_reason.replace("_", " ")})`;
  return `${names.get(g.winner_slot) ?? "?"} won${g.win_turn ? ` in round ${g.win_turn}` : ""}`;
}

/** The run's games, each linking to its replay. */
export function GameList({ runId, decks }: { runId: number | string; decks: { slot: number; name: string }[] }) {
  const apiBase = `/runs/${runId}`;
  const router = useRouter();
  const [games, setGames] = useState<GameSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [jump, setJump] = useState("");
  const [error, setError] = useState<unknown>(null);
  const names = new Map(decks.map((d) => [d.slot, d.name]));

  useEffect(() => {
    api<{ total: number; games: GameSummary[] }>(`${apiBase}/games?limit=${PAGE}&offset=${offset}`)
      .then((r) => {
        setGames(r.games);
        setTotal(r.total);
      })
      .catch(setError);
  }, [apiBase, offset]);

  if (!total && !error) return null;
  return (
    <Card className="space-y-3">
      <div>
        <h2 className="text-lg font-semibold">Game history</h2>
        <p className="text-sm text-ink-2">
          Open any game to watch it played back on the board, or read its log turn by turn. Hands and drawn cards stay
          hidden, as they would at the table.
        </p>
      </div>
      <ErrorNote error={error} />
      <ul className="divide-y divide-line">
        {games.map((g) => (
          <li key={g.index}>
            <Link
              href={links.replay(runId, g.index)}
              className="flex min-h-[44px] items-center justify-between gap-3 py-2 hover:bg-surface-2"
            >
              <span className="tabular text-ink-2">Game {g.index + 1}</span>
              <span className="text-right text-sm">{outcome(g, names)}</span>
            </Link>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="secondary" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
          Previous
        </Button>
        <span className="tabular text-sm text-ink-2">
          {total ? `${offset + 1}–${Math.min(offset + PAGE, total)} of ${total.toLocaleString()}` : ""}
        </span>
        <Button variant="secondary" disabled={offset + PAGE >= total} onClick={() => setOffset(offset + PAGE)}>
          Next
        </Button>
        <form
          className="flex items-center gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const n = Number(jump);
            if (Number.isInteger(n) && n >= 1) router.push(links.replay(runId, n - 1));
          }}
        >
          <input
            inputMode="numeric"
            aria-label="Game number"
            placeholder="Game #"
            value={jump}
            onChange={(e) => setJump(e.target.value.replace(/\D/g, ""))}
            className="w-24"
          />
          <Button variant="secondary" type="submit">
            Open
          </Button>
        </form>
      </div>
    </Card>
  );
}

/** One game's public play log, grouped by turn. */
export function PlayLog({ runId, index }: { runId: string; index: string }) {
  const apiPath = `/runs/${runId}/games/${index}/log`;
  const backHref = links.run(runId);
  const replayHref = links.replay(runId, index);
  const [log, setLog] = useState<PlayLogData | null>(null);
  const [error, setError] = useState<unknown>(null);
  useEffect(() => {
    api<PlayLogData>(apiPath).then(setLog).catch(setError);
  }, [apiPath]);

  if (error) return <ErrorNote error={error} />;
  if (!log) return <p className="text-muted">Loading…</p>;
  const color = (seat: number | null) => (seat == null ? "var(--axis)" : DECK_COLORS[log.seats[seat]?.slot ?? 0]);
  const name = (seat: number | null) => (seat == null ? "" : (log.seats[seat]?.name ?? ""));
  const winner = log.seats.find((s) => s.slot === log.winner_slot);
  return (
    <div className="space-y-5">
      <header>
        <Link href={backHref} className="inline-flex min-h-[44px] items-center text-sm text-accent">
          ← Back to the report
        </Link>
        <h1 className="text-2xl font-semibold tracking-tight">Game {log.index + 1}</h1>
        <p className="mt-1 text-ink-2">
          {winner
            ? `${winner.name} won${log.win_turn ? ` in round ${log.win_turn}` : ""}`
            : `No winner (${log.end_reason})`}
          {log.available && (
            <>
              {" · "}
              <Link href={replayHref} className="text-accent">
                Watch the replay
              </Link>
            </>
          )}
        </p>
      </header>

      <Card>
        <h2 className="mb-2 text-sm font-semibold">Seats</h2>
        <ul className="flex flex-wrap gap-x-5 gap-y-2 text-sm">
          {log.seats.map((s) => (
            <li key={s.seat} className="flex items-center gap-2">
              <span aria-hidden className="h-3 w-3 rounded-full" style={{ background: DECK_COLORS[s.slot] }} />
              Seat {s.seat + 1}: {s.name}
              {s.seat === 0 && <span className="text-muted">(goes first)</span>}
            </li>
          ))}
        </ul>
      </Card>

      {!log.available && (
        <p className="text-ink-2">This game&apos;s log isn&apos;t stored any more, so only the result is shown.</p>
      )}

      {log.turns.map((t, i) => (
        <Card key={i} className="space-y-2">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h2 className="flex items-center gap-2 font-semibold">
              {t.kind === "setup" ? (
                "Before the game"
              ) : (
                <>
                  <span aria-hidden className="h-3 w-3 rounded-full" style={{ background: color(t.active) }} />
                  Round {t.round} · {name(t.active)}
                </>
              )}
            </h2>
            {t.life && (
              <p className="tabular text-xs text-ink-2">
                Life:{" "}
                {t.life.map((l, s) => (
                  <span key={s} className="ml-2 whitespace-nowrap">
                    {name(s)} {l}
                  </span>
                ))}
              </p>
            )}
          </div>
          {t.lines.length ? (
            <ol className="space-y-1 text-sm">
              {t.lines.map((ln, j) => (
                <li key={j} className="flex gap-2 break-words">
                  <span
                    aria-hidden
                    className="mt-1.5 h-2 w-2 shrink-0 rounded-full"
                    style={{ background: color(ln.seat) }}
                  />
                  <span className="min-w-0">{ln.text}</span>
                </li>
              ))}
            </ol>
          ) : (
            <p className="text-sm text-muted">Nothing visible happened.</p>
          )}
        </Card>
      ))}
    </div>
  );
}
