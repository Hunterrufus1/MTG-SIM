"use client";

import { useEffect, useRef, useState } from "react";
import { DECK_COLORS } from "@/components/games";
import { stackPermanents, type Look } from "@/lib/stacks";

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
  /** Current power/toughness ("3/2") after counters, pumps and static abilities (older replays have none). */
  pt?: Record<string, string>;
  /** Counters on each permanent, by kind ({"-1/-1": 1}); older replays have none. */
  counters?: Record<string, Record<string, number>>;
  /** Each player's threat score at the start of the turn (older replays have none). */
  threat?: Record<string, number>;
};

export type SeatInfo = { seat: number; slot: number; name: string };

/** A card picked on the board, to look up on Scryfall. */
export type PickedCard = { name: string; token: boolean };

type Ctx = {
  cards: Record<string, CardInfo>;
  tapped: Set<number>;
  attacking: Set<number>;
  power: BoardState["power"];
  pt: NonNullable<BoardState["pt"]>;
  counters: NonNullable<BoardState["counters"]>;
  onCard?: (card: PickedCard) => void;
};

const chipLook = "inline-flex max-w-full items-center gap-1 rounded border px-1.5 py-0.5 text-xs";

/** A card's name as a button that opens its details, or plain text for a face-down card. */
function Pick({
  ctx,
  name,
  token,
  children,
}: {
  ctx: Ctx;
  name: string | null;
  token?: boolean;
  children: React.ReactNode;
}) {
  if (name == null || !ctx.onCard) return <>{children}</>;
  return (
    <button
      type="button"
      onClick={() => ctx.onCard?.({ name, token: Boolean(token) })}
      className="inline-flex min-w-0 max-w-full items-center gap-1 text-left underline-offset-2 hover:underline"
    >
      {children}
    </button>
  );
}

const scryfallName = (c: PickedCard) => (c.token ? c.name.replace(/ Token$/, "") : c.name);

/** Scryfall's page for a card (a search that lands on the card when the name is exact). */
export function scryfallUrl(c: PickedCard) {
  const q = c.token ? `!"${scryfallName(c)}" t:token include:extras` : `!"${c.name}"`;
  return `https://scryfall.com/search?q=${encodeURIComponent(q)}`;
}

/** The card's details: its image from Scryfall and a link to read it there. Esc or the backdrop closes it. */
export function CardDialog({ card, onClose }: { card: PickedCard; onClose: () => void }) {
  const close = useRef<HTMLButtonElement>(null);
  const [imageFailed, setImageFailed] = useState(false);
  useEffect(() => {
    close.current?.focus();
    const h = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  const image = `https://api.scryfall.com/cards/named?exact=${encodeURIComponent(scryfallName(card))}&format=image&version=normal`;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="card-dialog-title"
        onClick={(e) => e.stopPropagation()}
        className="max-h-full w-full max-w-sm space-y-3 overflow-y-auto rounded-lg border border-line bg-surface p-4"
      >
        <h2 id="card-dialog-title" className="text-lg font-semibold">
          {card.name}
        </h2>
        {!card.token && !imageFailed && (
          // Scryfall serves the card image; a plain img keeps it off our server and out of the build.
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={image}
            alt={`${card.name} card`}
            width={488}
            height={680}
            className="h-auto w-full rounded-[4.75%]"
            onError={() => setImageFailed(true)}
          />
        )}
        {(card.token || imageFailed) && <p className="text-sm text-ink-2">Open it on Scryfall to read the card.</p>}
        <div className="flex flex-wrap gap-2">
          <a
            href={scryfallUrl(card)}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex min-h-[44px] items-center rounded-md bg-accent px-4 text-sm font-medium text-accent-ink"
          >
            Read it on Scryfall ↗
          </a>
          <button
            ref={close}
            type="button"
            onClick={onClose}
            className="inline-flex min-h-[44px] items-center rounded-md border border-line px-4 text-sm"
          >
            Close
          </button>
        </div>
        <p className="text-xs text-muted">Card image and text from Scryfall.</p>
      </div>
    </div>
  );
}

function cardName(ctx: Ctx, ref: number) {
  const c = ctx.cards[String(ref)];
  return c?.name ?? "Face-down card";
}

/** Everything a chip shows about one permanent, which is also what decides if two permanents stack. */
function view(ctx: Ctx, refId: number, showPt?: boolean, owners?: Owners) {
  const c = ctx.cards[String(refId)];
  // a permanent controlled by someone other than its owner (stolen, or cast from their exile)
  const stolenFrom = owners && c?.owner != null && c.owner !== owners.seat ? c.owner : null;
  const tapped = ctx.tapped.has(refId);
  const attacking = ctx.attacking.has(refId);
  const power = ctx.power[String(refId)];
  const current = ctx.pt[String(refId)];
  // The engine logs current power/toughness whenever it changes; older replays only know power (from the
  // combat and end-step checks) and the toughness the card was cast with.
  const pt = showPt
    ? (current ??
      (power != null && c?.pt ? `${power}/${c.pt.split("/")[1]}` : (c?.pt ?? (power != null ? `${power}/?` : ""))))
    : "";
  const counters = Object.fromEntries(Object.entries(ctx.counters[String(refId)] ?? {}).filter(([, n]) => n > 0));
  const look: Look = {
    name: c?.name ?? null,
    token: Boolean(c?.token),
    commander: Boolean(c?.commander),
    stolenFrom,
    tapped,
    attacking,
    pt,
    counters,
  };
  return { c, look };
}

function Chip({
  ctx,
  refId,
  count = 1,
  showPt,
  owners,
}: {
  ctx: Ctx;
  refId: number;
  /** How many permanents that look the same this chip stands for. */
  count?: number;
  showPt?: boolean;
  owners?: Owners;
}) {
  const { c, look } = view(ctx, refId, showPt, owners);
  const { tapped, attacking, pt } = look;
  const ownedBy = look.stolenFrom != null ? (owners?.names[look.stolenFrom] ?? "another player") : null;
  const current = ctx.pt[String(refId)];
  const changed = Boolean(current && c?.pt && current !== c.pt);
  const counters = Object.entries(look.counters);
  const counterText = counters.map(([kind, n]) => `${n} ${kind} counter${n === 1 ? "" : "s"}`);
  const states = [
    attacking && "attacking",
    tapped && "tapped",
    c?.token && "token",
    c?.commander && "commander",
    ownedBy && `owned by ${ownedBy}`,
    changed && `printed ${c?.pt}`,
    ...counterText,
  ].filter(Boolean);
  const name = count > 1 ? `${count} × ${cardName(ctx, refId)}` : cardName(ctx, refId);
  return (
    <li
      title={states.length ? `${name} (${states.join(", ")}${count > 1 ? " each" : ""})` : name}
      className={`${chipLook} ${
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
      {ownedBy && (
        <span aria-label={`owned by ${ownedBy}`} className="text-muted">
          ⇄
        </span>
      )}
      <Pick ctx={ctx} name={c?.name ?? null} token={c?.token}>
        <span className="truncate">{cardName(ctx, refId)}</span>
      </Pick>
      {counters.map(([kind, n]) => (
        <span
          key={kind}
          aria-label={`${n} ${kind} counter${n === 1 ? "" : "s"}`}
          className="tabular shrink-0 rounded bg-surface-2 px-1 text-ink-2"
        >
          {n > 1 ? `${kind}×${n}` : kind}
        </span>
      ))}
      {pt && (
        <span
          className={`tabular shrink-0 ${changed ? "font-semibold text-ink" : "text-ink-2"}`}
          aria-label={changed ? `${pt}, printed ${c?.pt}` : undefined}
        >
          {pt}
        </span>
      )}
      {count > 1 && (
        <span className="tabular shrink-0 font-semibold text-ink" aria-label={`${count} of them`}>
          ×{count}
        </span>
      )}
    </li>
  );
}

/** The seat a battlefield group belongs to, and every seat's deck name, to mark cards it doesn't own. */
type Owners = { seat: number; names: Record<number, string> };

function Group({
  label,
  refs,
  ctx,
  showPt,
  owners,
  stack,
}: {
  label: string;
  refs: number[];
  ctx: Ctx;
  showPt?: boolean;
  owners?: Owners;
  /** Show permanents that look the same as one chip with a count ("Scute Swarm 1/1 ×64"). */
  stack?: boolean;
}) {
  if (!refs.length) return null;
  return (
    <div>
      <h4 className="mb-1 text-xs font-medium text-muted">
        {label} <span className="tabular">({refs.length})</span>
      </h4>
      <ul className="flex flex-wrap gap-1">
        {(stack
          ? stackPermanents(refs, (r) => view(ctx, r, showPt, owners).look)
          : refs.map((r) => ({ ref: r, refs: [r] }))
        ).map((s) => (
          <Chip key={s.ref} ctx={ctx} refId={s.ref} count={s.refs.length} showPt={showPt} owners={owners} />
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
          <li key={name} className={`${chipLook} border-line`}>
            <Pick ctx={ctx} name={name}>
              <span className="truncate">{name}</span>
            </Pick>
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
  const owners: Owners = { seat: info.seat, names: Object.fromEntries(seats.map((s) => [s.seat, s.name])) };
  const kinds = (r: number) => ctx.cards[String(r)]?.kind;
  const lands = zones.bf.filter((r) => kinds(r) === "land");
  const creatures = zones.bf.filter((r) => kinds(r) === "creature" || ctx.power[String(r)] != null);
  const other = zones.bf.filter((r) => !lands.includes(r) && !creatures.includes(r));
  const hand = zones.hand;
  const threat = zones.out ? undefined : board.threat?.[String(info.seat)];
  const topThreat =
    threat != null &&
    Object.values(board.threat ?? {}).length > 2 &&
    threat >= Math.max(...Object.values(board.threat ?? {}));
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
          {threat != null && (
            <p className="tabular text-xs text-ink-2" title="How dangerous the AI thinks this player is">
              Threat {threat}
              {topThreat && " · highest"}
            </p>
          )}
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
      <Group label="Creatures" refs={creatures} ctx={ctx} showPt owners={owners} stack />
      <Group label="Other permanents" refs={other} ctx={ctx} owners={owners} stack />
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
  onCard,
}: {
  seats: SeatInfo[];
  board: BoardState;
  cards: Record<string, CardInfo>;
  active: number | null;
  /** Called when a card's name is clicked; without it the names are plain text. */
  onCard?: (card: PickedCard) => void;
}) {
  const ctx: Ctx = {
    cards,
    tapped: new Set(board.tapped),
    attacking: new Set(board.attacking),
    power: board.power ?? {},
    pt: board.pt ?? {},
    counters: board.counters ?? {},
    onCard,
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
