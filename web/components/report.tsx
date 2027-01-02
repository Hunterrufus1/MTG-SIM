"use client";

import { useMemo, useState, type ReactNode } from "react";
import { interval, pct, type CardImpact, type CardRow, type Rate, type Report } from "@/lib/api";
import { Card } from "./ui";

const DECK_COLORS = ["var(--deck-1)", "var(--deck-2)", "var(--deck-3)", "var(--deck-4)"];
/** End reasons of games the engine didn't play to the end. The report counts them as draws. */
const STOPPED_LABEL: Record<string, string> = {
  error: "engine errors",
  timeout: "time limit",
  event_limit: "event limit",
};

const WIN_TYPE_LABEL: Record<string, string> = {
  combat: "Combat damage",
  commander_damage: "Commander damage",
  noncombat: "Noncombat (drain, burn)",
  alt_win: "Combo / alternate win",
  poison: "Poison",
  mill: "Mill",
  concede: "Concede",
  unknown: "Unknown",
};

function Section({ title, note, children }: { title: string; note?: ReactNode; children: ReactNode }) {
  return (
    <Card className="space-y-3">
      <div>
        <h2 className="text-lg font-semibold">{title}</h2>
        {note && <p className="text-sm text-ink-2">{note}</p>}
      </div>
      {children}
    </Card>
  );
}

function Swatch({ slot }: { slot: number }) {
  return (
    <span
      aria-hidden
      className="inline-block h-3 w-3 shrink-0 rounded-sm"
      style={{ background: DECK_COLORS[slot % DECK_COLORS.length] }}
    />
  );
}

function Table({ head, rows, caption }: { head: ReactNode[]; rows: ReactNode[][]; caption?: string }) {
  return (
    <div className="-mx-4 overflow-x-auto px-4 sm:mx-0 sm:px-0">
      <table className="w-full min-w-max text-sm tabular">
        {caption && <caption className="sr-only">{caption}</caption>}
        <thead>
          <tr className="border-b border-line text-left text-ink-2">
            {head.map((h, i) => (
              <th key={i} scope="col" className={`py-2 pr-4 font-medium ${i > 0 ? "text-right" : ""}`}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-b border-line last:border-0">
              {r.map((c, j) =>
                j === 0 ? (
                  <th key={j} scope="row" className="py-2 pr-4 text-left font-normal">
                    {c}
                  </th>
                ) : (
                  <td key={j} className="py-2 pr-4 text-right">
                    {c}
                  </td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const RateCell = ({ r }: { r: Rate }) => (
  <span title={`${r.successes} of ${r.trials}; 95% interval ${interval(r)}`}>{pct(r.rate)}</span>
);

/** Win rate per deck: bar to the rate, whisker for the 95% interval, dashed line at the expected rate. */
function WinRateChart({ rep }: { rep: Report }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.min(1, Math.max(rep.expected_win_rate * 2, ...rep.win_rate.map((r) => r.high)) + 0.05);
  const x = (v: number) => `${(100 * v) / max}%`;
  return (
    <div>
      <ul className="space-y-4">
        {rep.decks.map((d, i) => {
          const r = rep.win_rate[i];
          return (
            <li
              key={i}
              onMouseEnter={() => setHover(i)}
              onMouseLeave={() => setHover(null)}
              onFocus={() => setHover(i)}
              onBlur={() => setHover(null)}
              tabIndex={0}
              className="outline-none"
            >
              <div className="mb-1 flex flex-wrap items-baseline justify-between gap-x-3 text-sm">
                <span className="flex items-center gap-2 font-medium">
                  <Swatch slot={i} />
                  {d}
                </span>
                <span className="tabular text-ink-2">
                  <strong className="text-ink">{pct(r.rate)}</strong> ({interval(r)})
                </span>
              </div>
              <div className="relative h-5 rounded-sm bg-surface-2" aria-hidden>
                <div
                  className="absolute inset-y-0 left-0 rounded-r"
                  style={{ width: x(r.rate), background: DECK_COLORS[i % 4] }}
                />
                <div
                  className="absolute top-1/2 h-0.5 -translate-y-1/2 bg-ink"
                  style={{ left: x(r.low), width: `calc(${x(r.high)} - ${x(r.low)})` }}
                />
                <div className="absolute inset-y-0.5 w-0.5 bg-ink" style={{ left: x(r.low) }} />
                <div className="absolute inset-y-0.5 w-0.5 bg-ink" style={{ left: x(r.high) }} />
                <div
                  className="absolute -inset-y-1 border-l-2 border-dashed border-muted"
                  style={{ left: x(rep.expected_win_rate) }}
                />
              </div>
              {hover === i && (
                <p role="tooltip" className="mt-1 text-xs text-ink-2">
                  {r.successes} wins in {r.trials} games. The true rate is likely between {interval(r)}.
                </p>
              )}
            </li>
          );
        })}
      </ul>
      <p className="mt-3 flex items-center gap-2 text-xs text-muted">
        <span aria-hidden className="inline-block h-3 border-l-2 border-dashed border-muted" />
        Expected if all decks were equal: {pct(rep.expected_win_rate, 0)}. The black line is the 95% interval.
      </p>
    </div>
  );
}

/** Histogram of the round each game was won in. */
function WinTurnChart({ rep }: { rep: Report }) {
  const [hover, setHover] = useState<string | null>(null);
  const hist = rep.win_turn.all.histogram;
  const keys = Object.keys(hist).map(Number);
  if (!keys.length) return <p className="text-sm text-ink-2">No wins yet.</p>;
  const lo = Math.min(...keys);
  const hi = Math.max(...keys);
  const rounds = Array.from({ length: hi - lo + 1 }, (_, i) => lo + i);
  const peak = Math.max(...Object.values(hist));
  return (
    <div>
      <div className="flex h-40 items-end gap-[2px]" role="img" aria-label="Games won by round">
        {rounds.map((r) => {
          const n = hist[String(r)] ?? 0;
          return (
            <div
              key={r}
              className="relative flex h-full flex-1 items-end"
              onMouseEnter={() => setHover(String(r))}
              onMouseLeave={() => setHover(null)}
            >
              <div
                className="w-full rounded-t"
                style={{ height: `${(100 * n) / peak}%`, minHeight: n ? 2 : 0, background: "var(--deck-1)" }}
              />
              {hover === String(r) && (
                <div className="absolute bottom-full left-1/2 z-10 mb-1 -translate-x-1/2 whitespace-nowrap rounded border border-line bg-surface px-2 py-1 text-xs shadow">
                  Round {r}: {n} game{n === 1 ? "" : "s"}
                </div>
              )}
            </div>
          );
        })}
      </div>
      <div className="mt-1 flex justify-between border-t border-line pt-1 text-xs text-muted tabular">
        <span>round {lo}</span>
        <span>round {hi}</span>
      </div>
    </div>
  );
}

function CardTable({ rows }: { rows: CardRow[] }) {
  const [showAll, setShowAll] = useState(false);
  const [sort, setSort] = useState<"delta" | "drawn">("delta");
  const shown = useMemo(() => {
    const r = rows.filter((x) => showAll || !x.low_sample);
    return [...r].sort((a, b) => (sort === "delta" ? b.delta - a.delta : b.games_drawn - a.games_drawn));
  }, [rows, showAll, sort]);
  const hidden = rows.filter((r) => r.low_sample).length;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <label className="flex items-center gap-2">
          Sort by
          <select className="w-auto" value={sort} onChange={(e) => setSort(e.target.value as "delta" | "drawn")}>
            <option value="delta">difference</option>
            <option value="drawn">games drawn</option>
          </select>
        </label>
        {hidden > 0 && (
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              className="h-5 w-5 shrink-0"
              checked={showAll}
              onChange={(e) => setShowAll(e.target.checked)}
            />
            Show {hidden} cards drawn in fewer than 30 games
          </label>
        )}
      </div>
      {shown.length === 0 ? (
        <p className="text-sm text-ink-2">No card was drawn in 30 or more games yet. Bigger runs fill this in.</p>
      ) : (
        <Table
          caption="Win rate when drawn"
          head={["Card", "Drawn in", "Win rate drawn", "Not drawn", "Difference"]}
          rows={shown.map((r) => [
            <span key="c" className={r.low_sample ? "text-muted" : ""}>
              {r.card}
            </span>,
            r.games_drawn,
            <span key="r" title={`95% interval ${interval(r.rate_drawn)}`}>
              {pct(r.rate_drawn.rate)} <span className="text-xs text-muted">({interval(r.rate_drawn)})</span>
            </span>,
            pct(r.rate_not_drawn.rate),
            <span key="d" className={r.delta > 0 ? "text-good" : r.delta < 0 ? "text-critical" : ""}>
              {r.delta > 0 ? "▲ +" : r.delta < 0 ? "▼ " : ""}
              {(100 * r.delta).toFixed(1)} pts
            </span>,
          ])}
        />
      )}
    </div>
  );
}

const RELIABILITY: Record<string, { label: string; text: string }> = {
  solid: { label: "Solid", text: "cast in 100+ games" },
  some: { label: "Some data", text: "cast in 30 to 99 games" },
  little: { label: "Little data", text: "cast in fewer than 30 games" },
};

function pts(x: number): string {
  const v = (100 * x).toFixed(1);
  return v === "0.0" || v === "-0.0" ? "0.0" : `${x > 0 ? "+" : ""}${v}`;
}

function ImpactTable({ rows }: { rows: CardImpact[] }) {
  const [showAll, setShowAll] = useState(false);
  const shown = rows.filter((r) => showAll || r.reliability !== "little");
  const hidden = rows.length - rows.filter((r) => r.reliability !== "little").length;
  return (
    <div className="space-y-2">
      {hidden > 0 && (
        <label className="flex min-h-[44px] items-center gap-2 text-sm">
          <input
            type="checkbox"
            className="h-5 w-5 shrink-0"
            checked={showAll}
            onChange={(e) => setShowAll(e.target.checked)}
          />
          Show {hidden} {hidden === 1 ? "card" : "cards"} cast in fewer than 30 games
        </label>
      )}
      {shown.length === 0 ? (
        <p className="text-sm text-ink-2">No card was cast in 30 or more games yet. Bigger runs fill this in.</p>
      ) : (
        <Table
          caption="Card impact"
          head={["Card", "Cast in", "Impact", "Verdict", "Reliability"]}
          rows={shown.map((r) => {
            const rel = RELIABILITY[r.reliability ?? "little"];
            return [
              <span key="c" className={r.reliability === "little" ? "text-muted" : ""}>
                {r.card}
              </span>,
              r.games_cast,
              <span key="i" title={`95% interval ${pts(r.low)} to ${pts(r.high)} points`}>
                {pts(r.impact)} pts{" "}
                <span className="whitespace-nowrap text-xs text-muted">
                  ({pts(r.low)} to {pts(r.high)})
                </span>
              </span>,
              <span
                key="v"
                className={r.verdict === "helps" ? "text-good" : r.verdict === "hurts" ? "text-critical" : "text-ink-2"}
              >
                {r.verdict === "helps" ? "▲ Helps" : r.verdict === "hurts" ? "▼ Hurts" : "Unclear"}
              </span>,
              <span
                key="b"
                title={rel.text}
                className="whitespace-nowrap rounded-full bg-surface-2 px-2 py-0.5 text-xs"
              >
                {rel.label}
              </span>,
            ];
          })}
        />
      )}
    </div>
  );
}

export function ReportView({ rep }: { rep: Report }) {
  const [deckTab, setDeckTab] = useState(0);
  const n = rep.games;
  if (n === 0) return <Card>No finished games yet.</Card>;
  const names = rep.decks;
  const sig = rep.significance;
  const stopped = Object.entries(STOPPED_LABEL)
    .filter(([reason]) => rep.end_reasons[reason] > 0)
    .map(([reason, label]) => `${label} ${rep.end_reasons[reason].toLocaleString()}`);
  return (
    <div className="space-y-5">
      {rep.rough && (
        <div role="note" className="rounded-md bg-warning-bg px-4 py-3 text-sm">
          <strong>⚠ Rough read only.</strong> {n} games is too few for firm conclusions; the intervals are wide.
        </div>
      )}
      {rep.partial && <p className="text-sm text-ink-2">Partial report from the {n} games finished so far.</p>}

      <Section title="Win rate" note={rep.seat_note ?? undefined}>
        <WinRateChart rep={rep} />
        {sig && (
          <div className="text-sm">
            <h3 className="mb-1 font-medium">Is the gap real?</h3>
            <ul className="space-y-1">
              {sig.map((s) => (
                <li key={`${s.a}-${s.b}`} className="text-ink-2">
                  {names[s.a]} vs {names[s.b]}: {(100 * Math.abs(s.diff)).toFixed(1)} pts apart,{" "}
                  {s.significant_holm ? (
                    <strong className="text-ink">✓ significant</strong>
                  ) : (
                    <span>not significant</span>
                  )}{" "}
                  <span className="text-xs text-muted">
                    (p = {s.p_holm < 0.001 ? "<0.001" : s.p_holm.toFixed(3)}, Holm-adjusted)
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </Section>

      <div className="grid gap-5 lg:grid-cols-2">
        <Section title="Win turn" note="The round each game was won in. A round is one turn for every player.">
          <WinTurnChart rep={rep} />
          <Table
            caption="Win round per deck"
            head={["Deck", "Wins", "Mean round", "Median"]}
            rows={names.map((d, i) => {
              const w = rep.win_turn.by_slot[i];
              return [d, w.count, w.mean?.toFixed(1) ?? "–", w.median?.toFixed(0) ?? "–"];
            })}
          />
        </Section>

        <Section title="How games end">
          <Table
            caption="Win types"
            head={["Win type", "Share of wins"]}
            rows={Object.entries(rep.win_type)
              .filter(([, r]) => r.successes > 0)
              .map(([k, r]) => [WIN_TYPE_LABEL[k] ?? k, <RateCell key={k} r={r} />])}
          />
          <p className="text-sm text-ink-2 tabular">
            Draws: {pct(rep.draw_rate.rate)} ({interval(rep.draw_rate)}) · Average game{" "}
            {rep.game_length.mean_rounds?.toFixed(1) ?? "–"} rounds, {rep.game_length.mean_seconds?.toFixed(0) ?? "–"} s
            to simulate
          </p>
          {stopped.length > 0 && (
            <p className="text-sm text-ink-2 tabular">
              Draws include games the simulator stopped: {stopped.join(", ")}. These aren&apos;t real draws.
            </p>
          )}
        </Section>
      </div>

      {rep.by_seat && (
        <Section
          title="Win rate by seat"
          note={`Seat 1 goes first. The first seat wins ${pct(rep.by_seat.first_seat.rate)} (${interval(rep.by_seat.first_seat)}), ${(100 * rep.by_seat.first_seat_advantage).toFixed(1)} pts from even.`}
        >
          <Table
            caption="Win rate by seat"
            head={["Deck", ...rep.by_seat.table[0].map((_, s) => `Seat ${s + 1}`)]}
            rows={names.map((d, i) => [d, ...rep.by_seat!.table[i].map((r, s) => <RateCell key={s} r={r} />)])}
          />
        </Section>
      )}

      {rep.elimination_order && (
        <Section title="Elimination order" note="How often each deck was knocked out 1st, 2nd or 3rd.">
          <Table
            caption="Elimination order"
            head={["Deck", "Out 1st", "Out 2nd", "Out 3rd"]}
            rows={names.map((d, i) => [
              d,
              ...["out_1", "out_2", "out_3"].map((k) => {
                const r = rep.elimination_order![i][k];
                return r ? <RateCell key={k} r={r} /> : "–";
              }),
            ])}
          />
        </Section>
      )}

      {rep.who_eliminates_whom && (
        <Section
          title="Who eliminates whom"
          note="Share of games where the row deck knocked out the column deck (by the last damage dealt)."
        >
          <Table
            caption="Who eliminates whom"
            head={["Eliminated by ↓", ...names]}
            rows={names.map((d, a) => [
              d,
              ...names.map((_, b) => (a === b ? "–" : <RateCell key={b} r={rep.who_eliminates_whom![a][b]} />)),
            ])}
          />
        </Section>
      )}

      {rep.combos && rep.combos.some((c) => c.length > 0) && (
        <Section
          title="Combos"
          note="The combos listed in each deck's hints: how often the whole combo was on the battlefield or cast, the first round it came together, and the deck's win rate with and without it."
        >
          <Table
            caption="Combos assembled"
            head={["Deck and combo", "Assembled", "Mean round", "Win rate with", "Without"]}
            rows={rep.combos.flatMap((combos, i) =>
              combos.map((c) => [
                <span key="c" className="flex items-baseline gap-2">
                  <Swatch slot={i} />
                  <span>
                    <span className="block text-xs text-muted">{names[i]}</span>
                    {c.cards.join(" + ")}
                  </span>
                </span>,
                <RateCell key="a" r={c.assembled} />,
                c.round.mean?.toFixed(1) ?? "–",
                c.win_rate_assembled.trials ? <RateCell key="w" r={c.win_rate_assembled} /> : "–",
                c.win_rate_not_assembled.trials ? <RateCell key="n" r={c.win_rate_not_assembled} /> : "–",
              ]),
            )}
          />
        </Section>
      )}

      <Section
        title="Mulligans and AI reliability"
        note="Blunders are a heuristic count; higher means the AI may be playing that deck badly."
      >
        <Table
          caption="Mulligans and blunders"
          head={["Deck", "Mulligans per game", "Kept 7", "Blunders per 100 turns"]}
          rows={names.map((d, i) => [
            d,
            rep.mulligans[i].mean?.toFixed(2) ?? "–",
            <RateCell key="k" r={rep.mulligans[i].keep_7} />,
            rep.blunders?.[i]?.total_per_100_turns?.toFixed(1) ?? "–",
          ])}
        />
      </Section>

      {rep.card_win_rate && (
        <Section
          title="Win rate when a card is drawn"
          note="Basic lands and commanders left out. Long games draw more cards, so compare the difference column, not the raw rate."
        >
          <div role="tablist" className="flex flex-wrap gap-2">
            {names.map((d, i) => (
              <button
                key={i}
                role="tab"
                aria-selected={deckTab === i}
                onClick={() => setDeckTab(i)}
                className={`flex min-h-[44px] items-center gap-2 rounded-md px-3 text-sm ${deckTab === i ? "bg-surface-2 font-semibold" : "text-ink-2"}`}
              >
                <Swatch slot={i} />
                {d}
              </button>
            ))}
          </div>
          <CardTable rows={rep.card_win_rate[deckTab] ?? []} />
        </Section>
      )}

      {rep.card_impact && (
        <Section
          title={`Card impact: ${names[deckTab] ?? ""}`}
          note="Win rate in the games this deck cast the card (or played it, for a nonbasic land), minus the deck's overall win rate. Helps or Hurts only when the whole 95% range is on one side of zero; pick the deck in the tabs above."
        >
          <ImpactTable rows={rep.card_impact[deckTab] ?? []} />
        </Section>
      )}
    </div>
  );
}
