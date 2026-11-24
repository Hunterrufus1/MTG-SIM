"use client";

import { DECK_COLORS } from "@/components/games";

/** One card in the replay's card table. Face-down cards have no name unless hands are shown. */
export type CardInfo = {
  name: string | null;
  owner: number | null;
  kind?: "land" | "creature";
  pt?: string;
  commander?: boolean;
  token?: boolean;
  face_down?: boolean;
};

export type SeatZones = {
  bf: number[];
  gy: number[];
  ex: number[];
  cz: number[];
  hand: number | number[];
  out: boolean;
};

export type BoardState = {
  life: number[];
  cmdr: Record<string, number>;
  stack: number[];
  seats: SeatZones[];
  tapped: number[];
  attacking: number[];
  power: Record<string, number>;
};

export type SeatInfo = { seat: number; slot: number; name: string };

type Ctx = { cards: Record<string, CardInfo>; tapped: Set<number>; attacking: Set<number>; power: BoardState["power"] };

function cardName(ctx: Ctx, ref: number) {
  const c = ctx.cards[String(ref)];
  return c?.name ?? "Face-down card";
}

function Chip({ ctx, refId, showPt }: { ctx: Ctx; refId: number; showPt?: boolean }) {
  const c = ctx.cards[String(refId)];
  const tapped = ctx.tapped.has(refId);
  const attacking = ctx.attacking.has(refId);
  const power = ctx.power[String(refId)];
  // Power comes from the latest combat or end-step check; toughness only from the card as cast.
  const pt = showPt
    ? power != null && c?.pt
      ? `${power}/${c.pt.split("/")[1]}`
      : (c?.pt ?? (power != null ? `${power}/?` : ""))
    : "";
  const states = [
    attacking && "attacking",
    tapped && "tapped",
    c?.token && "token",
    c?.commander && "commander",
  ].filter(Boolean);
  return (
    <li
      title={states.length ? `${cardName(ctx, refId)} (${states.join(", ")})` : cardName(ctx, refId)}
      className={`inline-flex max-w-full items-center gap-1 rounded border px-1.5 py-0.5 text-xs ${
        attacking ? "border-accent" : "border-line"
      } ${tapped ? "bg-surface-2 text-ink-2" : "bg-surface"} ${c?.name == null ? "italic text-muted" : ""}`}
    >
      {tapped && (
        <span aria-label="tapped" className="text-muted">
          ↷
        </span>
      )}
      {c?.commander && (
        <span aria-label="commander" className="text-muted">
          ★
        </span>
      )}
      <span className="truncate">{cardName(ctx, refId)}</span>
      {pt && <span className="tabular shrink-0 text-ink-2">{pt}</span>}
    </li>
  );
}

function Group({ label, refs, ctx, showPt }: { label: string; refs: number[]; ctx: Ctx; showPt?: boolean }) {
  if (!refs.length) return null;
  return (
    <div>
      <h4 className="mb-1 text-xs font-medium text-muted">
        {label} <span className="tabular">({refs.length})</span>
      </h4>
      <ul className="flex flex-wrap gap-1">
        {refs.map((r) => (
          <Chip key={r} ctx={ctx} refId={r} showPt={showPt} />
        ))}
      </ul>
    </div>
  );
}

/** Lands stacked by name ("Forest ×4"), untapped first. */
function Lands({ refs, ctx }: { refs: number[]; ctx: Ctx }) {
  if (!refs.length) return null;
  const counts = new Map<string, { n: number; tapped: number }>();
  for (const r of refs) {
    const name = cardName(ctx, r);
    const e = counts.get(name) ?? { n: 0, tapped: 0 };
    e.n += 1;
    if (ctx.tapped.has(r)) e.tapped += 1;
    counts.set(name, e);
  }
  return (
    <div>
      <h4 className="mb-1 text-xs font-medium text-muted">
        Lands <span className="tabular">({refs.length})</span>
      </h4>
      <ul className="flex flex-wrap gap-1">
        {[...counts.entries()].map(([name, e]) => (
          <li key={name} className="inline-flex items-center gap-1 rounded border border-line px-1.5 py-0.5 text-xs">
            <span className="truncate">{name}</span>
            {e.n > 1 && <span className="tabular text-ink-2">×{e.n}</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}

function SeatPanel({
  info,
  zones,
  board,
  ctx,
  active,
  seats,
}: {
  info: SeatInfo;
  zones: SeatZones;
  board: BoardState;
  ctx: Ctx;
  active: boolean;
  seats: SeatInfo[];
}) {
  const kinds = (r: number) => ctx.cards[String(r)]?.kind;
  const lands = zones.bf.filter((r) => kinds(r) === "land");
  const creatures = zones.bf.filter((r) => kinds(r) === "creature" || ctx.power[String(r)] != null);
  const other = zones.bf.filter((r) => !lands.includes(r) && !creatures.includes(r));
  const hand = zones.hand;
  const cmdrTaken = seats
    .filter((s) => s.seat !== info.seat)
    .map((s) => ({ from: s, n: board.cmdr[`${s.seat}->${info.seat}`] ?? 0 }))
    .filter((x) => x.n > 0);
  return (
    <section
      aria-label={`Seat ${info.seat + 1}: ${info.name}`}
      className={`min-w-0 space-y-2 rounded-lg border bg-surface p-3 ${active ? "border-accent" : "border-line"} ${
        zones.out ? "opacity-60" : ""
      }`}
    >
      <header className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="flex items-center gap-2 font-semibold">
            <span
              aria-hidden
              className="h-3 w-3 shrink-0 rounded-full"
              style={{ background: DECK_COLORS[info.slot] }}
            />
            <span className="truncate">{info.name}</span>
          </h3>
          <p className="text-xs text-ink-2">
            Seat {info.seat + 1}
            {active && " · taking their turn"}
            {zones.out && " · eliminated"}
          </p>
        </div>
        <div className="text-right">
          <p
            className="tabular text-2xl font-semibold leading-none"
            aria-label={`${board.life[info.seat] ?? "?"} life`}
          >
            {board.life[info.seat] ?? "?"}
          </p>
          <p className="tabular mt-1 text-xs text-ink-2">{Array.isArray(hand) ? hand.length : hand} in hand</p>
        </div>
      </header>
      {cmdrTaken.length > 0 && (
        <p className="text-xs text-ink-2">
          Commander damage taken:{" "}
          {cmdrTaken.map((x) => (
            <span key={x.from.seat} className="tabular mr-2 whitespace-nowrap">
              {x.from.name} {x.n}
            </span>
          ))}
        </p>
      )}
      <Group label="Command zone" refs={zones.cz} ctx={ctx} />
      <Group label="Creatures" refs={creatures} ctx={ctx} showPt />
      <Group label="Other permanents" refs={other} ctx={ctx} />
      <Lands refs={lands} ctx={ctx} />
      {Array.isArray(hand) && <Group label="Hand" refs={hand} ctx={ctx} />}
      <details className="text-xs">
        <summary className="flex min-h-[44px] cursor-pointer items-center text-ink-2">
          Graveyard {zones.gy.length} · Exile {zones.ex.length}
        </summary>
        <div className="space-y-2 pb-1">
          <Group label="Graveyard" refs={[...zones.gy].reverse()} ctx={ctx} />
          <Group label="Exile" refs={[...zones.ex].reverse()} ctx={ctx} />
        </div>
      </details>
    </section>
  );
}

/** The whole table at one moment: the stack, then one panel per seat (one column on phones). */
export function Board({
  seats,
  board,
  cards,
  active,
}: {
  seats: SeatInfo[];
  board: BoardState;
  cards: Record<string, CardInfo>;
  active: number | null;
}) {
  const ctx: Ctx = {
    cards,
    tapped: new Set(board.tapped),
    attacking: new Set(board.attacking),
    power: board.power ?? {},
  };
  return (
    <div className="space-y-3">
      {board.stack.length > 0 && (
        <div className="rounded-lg border border-line bg-surface-2 p-3">
          <Group label="On the stack (top first)" refs={[...board.stack].reverse()} ctx={ctx} />
        </div>
      )}
      <div className="grid gap-3 md:grid-cols-2">
        {seats.map((s) => (
          <SeatPanel
            key={s.seat}
            info={s}
            zones={board.seats[s.seat] ?? { bf: [], gy: [], ex: [], cz: [], hand: 0, out: false }}
            board={board}
            ctx={ctx}
            active={active === s.seat}
            seats={seats}
          />
        ))}
      </div>
    </div>
  );
}
