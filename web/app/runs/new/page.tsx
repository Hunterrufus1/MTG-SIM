"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { links } from "@/lib/links";
import { duration, games } from "@/lib/runsize";
import { askForNotifications } from "@/components/appstatus";
import { api, ApiError, type DeckSummary, type Presets, type Rules, type Run } from "@/lib/api";
import { Button, ButtonLink, Card, ErrorNote, Field, PageTitle } from "@/components/ui";

type Pod = { id: number; name: string; format: string; decks: { slot: number; deck_id: number | null }[] };

const SIZE_TEXT: Record<number, string> = {
  10: "Quick look, a rough read.",
  100: "Standard report.",
  1000: "Deep run with card impact. Plays in the background while the app is open; you get a notification.",
};
type Size = number | "watch" | "custom" | "time"; // a number is one of the preset sizes

/** A whole number from what the user typed ("2,500" works), or null. */
function wholeNumber(text: string): number | null {
  const t = text.replace(/[,\s]/g, "");
  return /^\d+$/.test(t) ? Number(t) : null;
}

function NewRun() {
  const router = useRouter();
  const [decks, setDecks] = useState<DeckSummary[]>([]);
  const [pods, setPods] = useState<Pod[]>([]);
  const [presets, setPresets] = useState<Presets | null>(null);
  const [players, setPlayers] = useState<2 | 4>(4);
  const [slots, setSlots] = useState<(number | "")[]>(["", "", "", ""]);
  const [preset, setPreset] = useState("standard");
  const [custom, setCustom] = useState(false);
  const [rules, setRules] = useState<Rules | null>(null);
  const [size, setSize] = useState<Size>(100);
  const [customGames, setCustomGames] = useState("250");
  const [timeText, setTimeText] = useState("30");
  const [timeUnit, setTimeUnit] = useState<"minutes" | "hours">("minutes");
  const [notify, setNotify] = useState(true);
  const [lookAhead, setLookAhead] = useState(false);
  const [seed, setSeed] = useState("");
  const [podName, setPodName] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    Promise.all([api<DeckSummary[]>("/decks"), api<Presets>("/rules/presets"), api<Pod[]>("/pods")])
      .then(([d, p, pods]) => {
        setDecks(d);
        setPresets(p);
        setPods(pods);
      })
      .catch(setError);
  }, []);

  const fmt = players === 4 ? "4p" : "1v1";
  const base = presets?.presets[preset]?.[fmt] ?? null;
  useEffect(() => {
    if (base) setRules(base);
  }, [base]);

  const chosen = slots.slice(0, players);
  const count = size === "watch" ? 1 : size === "custom" ? wholeNumber(customGames) : size === "time" ? null : size;
  const typedTime = /^\d*\.?\d+$/.test(timeText.trim()) ? Number(timeText) : NaN;
  const minutes = size === "time" ? Math.round(typedTime * (timeUnit === "hours" ? 60 : 1)) : null;
  const sizeProblem =
    size === "custom" && presets && (count === null || count < 1 || count > presets.max_games)
      ? `Type a whole number from 1 to ${presets.max_games.toLocaleString()}.`
      : minutes !== null && presets && !(minutes >= 1 && minutes <= presets.max_minutes)
        ? `Type a time from 1 minute to ${presets.max_minutes / 60} hours.`
        : null;
  const decksChosen = chosen.every((s) => s !== "") && rules !== null;
  const ready = decksChosen && sizeProblem === null;
  const dupes = useMemo(() => new Set(chosen).size !== chosen.length, [chosen]);

  function pickPod(id: string) {
    const pod = pods.find((p) => String(p.id) === id);
    if (!pod) return;
    const n = pod.decks.length as 2 | 4;
    setPlayers(n);
    setSlots([...pod.decks.map((d) => d.deck_id ?? ""), "", "", ""].slice(0, 4) as (number | "")[]);
  }

  function set<K extends keyof Rules>(key: K, value: Rules[K]) {
    if (!rules) return;
    setRules({ ...rules, [key]: value });
  }

  async function savePod() {
    try {
      const p = await api<Pod>("/pods", { method: "POST", json: { name: podName, deck_ids: chosen } });
      setPods([p, ...pods]);
      setPodName("");
    } catch (e) {
      setError(e);
    }
  }

  const alwaysNotify = (count ?? 0) >= 1000;

  async function start(force = false) {
    if (!rules) return;
    setBusy(true);
    setError(null);
    const body = {
      deck_ids: chosen,
      ...(minutes !== null ? { time_limit_minutes: minutes } : { game_count: count }),
      mode: size === "watch" ? "spectate" : "batch",
      rules: custom ? { ...rules, preset: "custom" } : { preset },
      seed: seed ? Number(seed) : undefined,
      notify: alwaysNotify ? true : size === "watch" ? false : notify,
      look_ahead: lookAhead,
      force,
    };
    try {
      if (body.notify) void askForNotifications();
      const run = await api<Run>("/runs", { method: "POST", json: body });
      router.push(size === "watch" ? links.live(run.id) : links.run(run.id));
    } catch (e) {
      setError(e);
      setBusy(false);
    }
  }

  if (!presets) return error ? <ErrorNote error={error} /> : <p className="text-muted">Loading…</p>;
  if (decks.length < 2)
    return (
      <Card>
        <p className="mb-3">You need at least 2 saved decks to start a run.</p>
        <ButtonLink href="/decks">Add decks</ButtonLink>
      </Card>
    );

  const opts = presets.options;
  return (
    <div className="space-y-5">
      <Card className="space-y-4">
        <h2 className="text-lg font-semibold">Decks</h2>
        <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Players">
          {([4, 2] as const).map((n) => (
            <button
              key={n}
              role="radio"
              aria-checked={players === n}
              onClick={() => setPlayers(n)}
              className={`min-h-[44px] rounded-md border px-4 text-sm ${players === n ? "border-accent font-semibold" : "border-line"}`}
            >
              {n === 4 ? "4 players" : "1v1"}
            </button>
          ))}
          {pods.length > 0 && (
            <select className="w-auto" defaultValue="" onChange={(e) => pickPod(e.target.value)} aria-label="Saved pod">
              <option value="">Use a saved pod…</option>
              {pods.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          )}
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          {chosen.map((v, i) => (
            <Field key={i} label={`Deck ${i + 1}${i === 0 ? " (first seat in game 1)" : ""}`}>
              <select
                value={v}
                onChange={(e) => {
                  const next = [...slots];
                  next[i] = e.target.value ? Number(e.target.value) : "";
                  setSlots(next);
                }}
              >
                <option value="">Choose…</option>
                {decks.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}
                  </option>
                ))}
              </select>
            </Field>
          ))}
        </div>
        {dupes && decksChosen && (
          <p className="text-sm text-ink-2">The same deck is in more than one seat; that&apos;s allowed.</p>
        )}
        <p className="text-xs text-muted">Seats rotate across the run so every deck goes first equally often.</p>
        {decksChosen && (
          <div className="flex flex-wrap items-end gap-2">
            <Field label="Save these decks as a pod">
              <input value={podName} onChange={(e) => setPodName(e.target.value)} placeholder="Friday night" />
            </Field>
            <Button variant="secondary" onClick={savePod} disabled={!podName}>
              Save pod
            </Button>
          </div>
        )}
      </Card>

      <Card className="space-y-4">
        <h2 className="text-lg font-semibold">Rules</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Preset">
            <select value={preset} onChange={(e) => setPreset(e.target.value)}>
              <option value="standard">Standard Commander</option>
              <option value="duel">Duel Commander</option>
            </select>
          </Field>
          <label className="flex min-h-[44px] items-center gap-2 self-end text-sm">
            <input
              type="checkbox"
              className="h-5 w-5 shrink-0"
              checked={custom}
              onChange={(e) => setCustom(e.target.checked)}
            />
            Change settings
          </label>
        </div>
        {rules && (
          <div className="grid gap-3 sm:grid-cols-3">
            <Field label="Starting life">
              <input
                type="number"
                min={1}
                disabled={!custom}
                value={rules.starting_life}
                onChange={(e) => set("starting_life", Number(e.target.value))}
                list="life-options"
              />
              <datalist id="life-options">
                {opts.starting_life.map((o) => (
                  <option key={o} value={o} />
                ))}
              </datalist>
            </Field>
            <Field label="Commander damage loss" hint="0 = off">
              <input
                type="number"
                min={0}
                disabled={!custom}
                value={rules.commander_damage}
                onChange={(e) => set("commander_damage", Number(e.target.value))}
              />
            </Field>
            <Field label="Turn cap (draw)" hint="Rounds; 0 = none">
              <select
                disabled={!custom}
                value={rules.turn_cap}
                onChange={(e) => set("turn_cap", Number(e.target.value))}
              >
                {opts.turn_cap.map((o) => (
                  <option key={o} value={o}>
                    {o === 0 ? "none" : o}
                  </option>
                ))}
              </select>
            </Field>
            <Field label="Banned list">
              <select disabled={!custom} value={rules.banned_list} onChange={(e) => set("banned_list", e.target.value)}>
                <option value="official">Official Commander</option>
                <option value="duel">Duel Commander</option>
                <option value="none">None</option>
              </select>
            </Field>
            <label className="flex min-h-[44px] items-center gap-2 text-sm">
              <input
                type="checkbox"
                className="h-5 w-5 shrink-0"
                disabled={!custom}
                checked={rules.first_mulligan_free}
                onChange={(e) => set("first_mulligan_free", e.target.checked)}
              />
              First mulligan free (London)
            </label>
            <label className="flex min-h-[44px] items-center gap-2 text-sm">
              <input
                type="checkbox"
                className="h-5 w-5 shrink-0"
                disabled={!custom}
                checked={rules.color_identity_check}
                onChange={(e) => set("color_identity_check", e.target.checked)}
              />
              Check colour identity
            </label>
          </div>
        )}
      </Card>

      <Card className="space-y-4">
        <h2 className="text-lg font-semibold">Run size</h2>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3" role="radiogroup" aria-label="Run size">
          <button
            role="radio"
            aria-checked={size === "watch"}
            onClick={() => setSize("watch")}
            className={`flex flex-col items-start rounded-md border p-3 text-left ${size === "watch" ? "border-accent" : "border-line"}`}
          >
            <span className="block font-semibold">Watch 1 game</span>
            <span className="text-xs text-ink-2">Spectate a single game live, on the board.</span>
          </button>
          {presets.run_sizes.map((n) => (
            <button
              key={n}
              role="radio"
              aria-checked={size === n}
              onClick={() => setSize(n)}
              className={`flex flex-col items-start rounded-md border p-3 text-left ${size === n ? "border-accent" : "border-line"}`}
            >
              <span className="block font-semibold tabular">{n.toLocaleString()} games</span>
              <span className="text-xs text-ink-2">{SIZE_TEXT[n]}</span>
            </button>
          ))}
          {(
            [
              ["custom", "Your own number", "Type how many games to play."],
              ["time", "Time limit", "As many games as fit in the time you give it."],
            ] as const
          ).map(([value, title, text]) => (
            <button
              key={value}
              role="radio"
              aria-checked={size === value}
              onClick={() => setSize(value)}
              className={`flex flex-col items-start rounded-md border p-3 text-left ${size === value ? "border-accent" : "border-line"}`}
            >
              <span className="block font-semibold">{title}</span>
              <span className="text-xs text-ink-2">{text}</span>
            </button>
          ))}
        </div>
        {size === "custom" && (
          <Field label="Number of games" hint="Under 100 games is a rough read. Card impact needs about 1,000.">
            <input
              inputMode="numeric"
              value={customGames}
              onChange={(e) => setCustomGames(e.target.value)}
              aria-invalid={sizeProblem !== null}
            />
          </Field>
        )}
        {size === "time" && (
          <div className="space-y-1">
            <div className="grid grid-cols-2 gap-3">
              <Field label="Play for">
                <input
                  inputMode="decimal"
                  value={timeText}
                  onChange={(e) => setTimeText(e.target.value)}
                  aria-invalid={sizeProblem !== null}
                />
              </Field>
              <Field label="Unit">
                <select value={timeUnit} onChange={(e) => setTimeUnit(e.target.value as "minutes" | "hours")}>
                  <option value="minutes">minutes</option>
                  <option value="hours">hours</option>
                </select>
              </Field>
            </div>
            <p className="text-xs text-muted">
              No new game starts once the time is up. Games already being played finish and count, so the run can go
              over by a few minutes. The clock stops while the app is closed.
            </p>
          </div>
        )}
        {sizeProblem && (
          <p role="alert" className="text-sm text-critical">
            {sizeProblem}
          </p>
        )}
        {!alwaysNotify && size !== "watch" && (
          <label className="flex min-h-[44px] items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="h-5 w-5 shrink-0"
              checked={notify}
              onChange={(e) => setNotify(e.target.checked)}
            />
            Notify me when it finishes
          </label>
        )}
        <label className="flex min-h-[44px] items-start gap-2 py-2 text-sm">
          <input
            type="checkbox"
            className="mt-0.5 h-5 w-5 shrink-0"
            checked={lookAhead}
            onChange={(e) => setLookAhead(e.target.checked)}
          />
          <span>
            <span className="block">Deep AI (look-ahead)</span>
            <span className="block text-xs text-ink-2">
              The AI tries out moves before making them. Games take about twice as long or more, and in our tests it
              made only slightly fewer mistakes.
            </span>
          </span>
        </label>
        <Field
          label="Seed (optional)"
          hint={
            size === "time"
              ? "The same seed and settings replay the same games in the same order; how many depends on the time."
              : "The same seed and settings replay the same games."
          }
        >
          <input inputMode="numeric" value={seed} onChange={(e) => setSeed(e.target.value.replace(/\D/g, ""))} />
        </Field>
      </Card>

      <ErrorNote error={error} />
      <div className="flex flex-wrap gap-3">
        <Button onClick={() => start(false)} disabled={!ready || busy}>
          {busy
            ? "Starting…"
            : size === "watch"
              ? "Start and watch"
              : sizeProblem
                ? "Start"
                : minutes !== null
                  ? `Play for ${duration(minutes)}`
                  : `Start ${games(count ?? 0)}`}
        </Button>
        {error instanceof ApiError && Boolean((error.detail as { decks?: unknown })?.decks) && (
          <Button variant="secondary" onClick={() => start(true)} disabled={busy}>
            Start anyway
          </Button>
        )}
      </div>
    </div>
  );
}

export default function NewRunPage() {
  return (
    <>
      <PageTitle sub="All seats are played by Forge's AI.">New run</PageTitle>
      <NewRun />
    </>
  );
}
