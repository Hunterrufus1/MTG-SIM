"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { Board, CardDialog, type BoardState, type CardInfo, type PickedCard, type SeatInfo } from "@/components/board";
import { DECK_COLORS } from "@/components/games";
import { Button, Card, ErrorNote } from "@/components/ui";

type Step = {
  turn: number;
  seat: number | null;
  text: string;
  board: Partial<BoardState> & { seats?: Record<string, BoardState["seats"][number]> };
};
type Turn = { kind: "setup" | "turn"; round: number; active: number | null };
type ReplayData = {
  index: number;
  seats: SeatInfo[];
  winner_slot: number | null;
  win_turn: number | null;
  end_reason: string;
  available: boolean;
  hands: boolean;
  turns: Turn[];
  cards: Record<string, CardInfo>;
  steps: Step[];
  done?: boolean; // live games only
  since?: number;
};

const SPEEDS = [1, 2, 4] as const;
const STEP_MS = 1200; // at 1x

/** The server sends each step's changes only; carry the rest forward to get every full board. */
export function fullBoards(steps: Step[]): BoardState[] {
  const out: BoardState[] = [];
  let cur: BoardState = {
    life: [],
    cmdr: {},
    stack: [],
    seats: [],
    tapped: [],
    attacking: [],
    power: {},
    pt: {},
    counters: {},
    threat: {},
  };
  for (const s of steps) {
    const { seats: changed, ...rest } = s.board;
    const seats = [...cur.seats];
    for (const [i, z] of Object.entries(changed ?? {})) seats[Number(i)] = z;
    cur = { ...cur, ...rest, seats };
    out.push(cur);
  }
  return out;
}

export function Replay({
  apiPath,
  backHref,
  logHref,
  canShowHands,
  live = false,
}: {
  apiPath: string;
  backHref: string;
  logHref: string;
  canShowHands: boolean;
  /** Follow a game as it's played: poll for new steps until it ends, and play them as they arrive. */
  live?: boolean;
}) {
  const [hands, setHands] = useState(false);
  const [data, setData] = useState<ReplayData | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [pos, setPos] = useState(0);
  const [playing, setPlaying] = useState(live);
  const [speed, setSpeed] = useState<(typeof SPEEDS)[number]>(1);
  const [picked, setPicked] = useState<PickedCard | null>(null);
  const pick = useCallback((card: PickedCard) => {
    setPlaying(false); // reading a card pauses the game
    setPicked(card);
  }, []);
  const unpick = useCallback(() => setPicked(null), []);

  useEffect(() => {
    if (!live) {
      api<ReplayData>(`${apiPath}${hands ? "?hands=true" : ""}`)
        .then(setData)
        .catch(setError);
      return;
    }
    // Live: ask for the steps after the ones we have; every step the server sends is final.
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let acc: ReplayData | null = null;
    const tick = async () => {
      try {
        const since = acc?.steps.length ?? 0;
        const r = await api<ReplayData>(`${apiPath}?since=${since}${hands ? "&hands=true" : ""}`);
        if (stopped) return;
        acc = acc && r.since === since ? { ...r, steps: [...acc.steps, ...r.steps] } : r;
        setData(acc);
        setError(null);
        if (r.done) return;
      } catch (e) {
        if (stopped) return;
        setError(e);
      }
      timer = setTimeout(tick, 1000);
    };
    tick();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [apiPath, hands, live]);

  const boards = useMemo(() => (data ? fullBoards(data.steps) : []), [data]);
  const last = Math.max(0, boards.length - 1);
  const at = Math.min(pos, last);

  useEffect(() => {
    if (!playing) return;
    if (at >= last) {
      // a live game keeps playing: the next step starts as soon as it arrives
      if (!live || data?.done) setPlaying(false);
      return;
    }
    const t = setTimeout(() => setPos((p) => Math.min(p + 1, last)), STEP_MS / speed);
    return () => clearTimeout(t);
  }, [playing, at, last, speed, live, data?.done]);

  const turnStart = useCallback(
    (dir: 1 | -1) => {
      if (!data) return;
      const cur = data.steps[at]?.turn ?? 0;
      if (dir === 1) {
        const i = data.steps.findIndex((s, k) => k > at && s.turn > cur);
        setPos(i === -1 ? last : i);
      } else {
        const first = data.steps.findIndex((s) => s.turn === cur);
        const target = first < at ? cur : cur - 1;
        const i = data.steps.findIndex((s) => s.turn >= target);
        setPos(Math.max(0, i));
      }
    },
    [data, at, last],
  );

  // Keyboard: space plays or pauses, arrows step, shift+arrows jump a turn.
  const keys = useRef<(e: KeyboardEvent) => void>(() => {});
  keys.current = (e: KeyboardEvent) => {
    if (picked) return; // the card dialog has the keyboard
    const tag = (e.target as HTMLElement | null)?.tagName;
    if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA" || tag === "BUTTON") return;
    if (e.key === " ") {
      e.preventDefault();
      setPlaying((p) => !p);
    } else if (e.key === "ArrowRight") {
      setPlaying(false);
      if (e.shiftKey) turnStart(1);
      else setPos(Math.min(at + 1, last));
    } else if (e.key === "ArrowLeft") {
      setPlaying(false);
      if (e.shiftKey) turnStart(-1);
      else setPos(Math.max(at - 1, 0));
    }
  };
  useEffect(() => {
    const h = (e: KeyboardEvent) => keys.current(e);
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  if (error && !data) return <ErrorNote error={error} />;
  if (!data) return <p className="text-muted">Loading the game…</p>;

  const winner = data.seats.find((s) => s.slot === data.winner_slot);
  const header = (
    <header>
      <Link href={backHref} className="inline-flex min-h-[44px] items-center text-sm text-accent">
        ← Back to the report
      </Link>
      <h1 className="flex flex-wrap items-center gap-2 text-2xl font-semibold tracking-tight">
        Game {data.index + 1} {live ? "" : "replay"}
        {live && !data.done && (
          <span className="rounded-full border border-critical px-2 py-0.5 text-xs font-medium text-critical">
            ● Live
          </span>
        )}
      </h1>
      <p className="mt-1 text-ink-2">
        {live && !data.done
          ? "Being played now. Moves appear as the engine makes them."
          : winner
            ? `${winner.name} won${data.win_turn ? ` in round ${data.win_turn}` : ""}`
            : `No winner (${data.end_reason})`}
        {(!live || data.done) && (
          <>
            {" · "}
            <Link href={logHref} className="text-accent">
              Read the full log
            </Link>
          </>
        )}
      </p>
      {error ? <ErrorNote error={error} /> : null}
    </header>
  );
  if (live && !data.done && !data.steps.length)
    return (
      <div className="space-y-5">
        {header}
        <p className="text-ink-2">Waiting for the game to start…</p>
      </div>
    );
  if (!data.available || !data.steps.length)
    return (
      <div className="space-y-5">
        {header}
        <p className="text-ink-2">This game&apos;s log isn&apos;t stored any more, so it can&apos;t be replayed.</p>
      </div>
    );

  const step = data.steps[at];
  const turn = data.turns[step.turn];
  const board = boards[at];
  const lineColor = (seat: number | null) => (seat == null ? "var(--axis)" : DECK_COLORS[data.seats[seat]?.slot ?? 0]);
  const turnLabel =
    turn?.kind === "turn" && turn.active != null
      ? `Round ${turn.round} · ${data.seats[turn.active]?.name ?? ""}`
      : "Before the game";
  const recent = data.steps
    .map((s, i) => ({ ...s, i }))
    .filter((s) => s.turn === step.turn && s.i <= at)
    .slice(-6);

  return (
    <div className="space-y-4">
      {header}

      <Card className="z-10 space-y-3 lg:sticky lg:top-0">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 className="font-semibold">{turnLabel}</h2>
          <span className="tabular text-sm text-ink-2">
            Step {at + 1} of {boards.length}
            {live && !data.done && "+"}
          </span>
        </div>
        <p className="flex min-h-[2.5rem] gap-2 text-sm" aria-live={playing ? "off" : "polite"}>
          <span
            aria-hidden
            className="mt-1.5 h-2 w-2 shrink-0 rounded-full"
            style={{ background: lineColor(step.seat) }}
          />
          <span className="min-w-0">{step.text}</span>
        </p>
        {live && !data.done && at >= last && playing && (
          <p className="text-xs text-muted">Waiting for the next move…</p>
        )}
        <input
          type="range"
          min={0}
          max={last}
          value={at}
          aria-label="Position in the game"
          onChange={(e) => {
            setPlaying(false);
            setPos(Number(e.target.value));
          }}
          className="h-11 w-full"
        />
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" aria-label="Previous turn" onClick={() => (setPlaying(false), turnStart(-1))}>
            ⏮
          </Button>
          <Button
            variant="secondary"
            aria-label="Step back"
            disabled={at === 0}
            onClick={() => (setPlaying(false), setPos(Math.max(at - 1, 0)))}
          >
            ◀
          </Button>
          <Button
            className="min-w-[88px]"
            onClick={() => {
              if (at >= last && (!live || data.done)) setPos(0);
              setPlaying((p) => !p);
            }}
          >
            {playing ? "Pause" : at >= last && (!live || data.done) ? "Replay" : "Play"}
          </Button>
          <Button
            variant="secondary"
            aria-label="Step forward"
            disabled={at >= last}
            onClick={() => (setPlaying(false), setPos(Math.min(at + 1, last)))}
          >
            ▶
          </Button>
          <Button variant="secondary" aria-label="Next turn" onClick={() => (setPlaying(false), turnStart(1))}>
            ⏭
          </Button>
          {live && !data.done && at < last - 3 && (
            <Button variant="secondary" onClick={() => (setPos(last), setPlaying(true))}>
              Catch up
            </Button>
          )}
          <div role="group" aria-label="Speed" className="flex">
            {SPEEDS.map((s) => (
              <button
                key={s}
                aria-pressed={speed === s}
                onClick={() => setSpeed(s)}
                className={`min-h-[44px] min-w-[44px] border border-line px-2 text-sm first:rounded-l-md last:rounded-r-md ${
                  speed === s ? "bg-accent text-accent-ink" : "bg-surface hover:bg-surface-2"
                }`}
              >
                {s}x
              </button>
            ))}
          </div>
          {canShowHands && (
            <label className="ml-auto flex min-h-[44px] items-center gap-2 text-sm">
              <input type="checkbox" checked={hands} onChange={(e) => setHands(e.target.checked)} />
              Show hands
            </label>
          )}
        </div>
      </Card>

      <div className="grid gap-4 lg:grid-cols-[1fr_18rem]">
        <Board
          seats={data.seats}
          board={board}
          cards={data.cards}
          active={turn?.kind === "turn" ? turn.active : null}
          onCard={pick}
        />
        <Card className="h-fit space-y-2">
          <h2 className="text-sm font-semibold">This turn so far</h2>
          <ol className="space-y-1 text-sm">
            {recent.map((s) => (
              <li key={s.i}>
                <button
                  onClick={() => (setPlaying(false), setPos(s.i))}
                  className={`flex min-h-[44px] w-full gap-2 rounded px-1 text-left hover:bg-surface-2 ${
                    s.i === at ? "font-medium" : "text-ink-2"
                  }`}
                >
                  <span
                    aria-hidden
                    className="mt-1.5 h-2 w-2 shrink-0 rounded-full"
                    style={{ background: lineColor(s.seat) }}
                  />
                  <span className="min-w-0 break-words">{s.text}</span>
                </button>
              </li>
            ))}
          </ol>
          <p className="text-xs text-muted">
            Space plays or pauses. Arrow keys step; Shift+arrows jump a turn. Click a card to read it; that pauses the
            game.
          </p>
        </Card>
      </div>
      {!data.hands && (
        <p className="text-xs text-muted">
          Hands show as a count, as they would at the table. Face-down cards stay hidden.
        </p>
      )}
      {picked && <CardDialog card={picked} onClose={unpick} />}
    </div>
  );
}
