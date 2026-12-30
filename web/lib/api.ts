// Thin client for the app's API (served at /api by the same local server). Types mirror the API's JSON.

import type { DeckHints, DeckPlan } from "@/lib/archetypes";

export type Rate = { successes: number; trials: number; rate: number; low: number; high: number };
export type Dist = { count: number; mean: number | null; median: number | null; histogram: Record<string, number> };

export type AppStatus = {
  version: string;
  repo: string;
  cards: {
    cards: number | null;
    aliases: number | null;
    syncing: boolean;
    step: string | null;
    error: string | null;
    finished_at?: string | null;
  };
  engine_problem: string | null;
  engines: number;
  engines_fixed: boolean;
  suggested_engines: number;
  max_engines: number;
  cpus: number;
  threads: number;
  memory_gb: number | null;
  data_folder: string;
  playing_run: number | null;
  auto_update: boolean;
  update: AppUpdate | null;
};

/** A newer release on GitHub and how far this copy is with installing it (backend/app/updates.py). */
export type AppUpdate = {
  enabled: boolean;
  auto: boolean;
  available: boolean;
  version: string | null;
  url: string | null;
  can_install: boolean;
  kind: "windows" | "appimage" | null;
  state: "idle" | "checking" | "downloading" | "ready" | "error";
  progress: number | null;
  error: string | null;
  checked_at: number | null;
};

export type DeckSummary = {
  id: number;
  name: string;
  commanders: string[];
  source_url: string | null;
  card_count: number;
  version_id: number | null;
  updated_at: string;
  cards?: { name: string; qty: number }[];
  errors?: string[];
  archetype_override?: string | null;
  forge_plan?: DeckPlan | null;
  hints?: DeckHints;
};

export type BlindSpots = {
  unplayable: string[];
  rarely_cast: { card: string; games_drawn: number; games_cast: number; cast_share: number }[];
  runs: number;
};

export type Parsed = {
  name: string;
  commanders: string[];
  cards: { name: string; qty: number }[];
  card_count: number;
  errors: string[];
  unknown_cards: string[];
  renamed_cards?: { from: string; to: string }[];
  cards_checked: boolean;
};

export type Rules = {
  preset: string;
  starting_life: number;
  commander_damage: number;
  banned_list: string;
  first_mulligan_free: boolean;
  turn_cap: number;
  color_identity_check: boolean;
  mulligan?: string;
};

export type Presets = {
  presets: Record<string, Record<"4p" | "1v1", Rules>>;
  options: Record<string, (number | string)[]>;
  run_sizes: number[];
  max_games: number;
  max_minutes: number;
};

export type Run = {
  id: number;
  status: "queued" | "running" | "cancelling" | "cancelled" | "finished" | "failed";
  format: "4p" | "1v1";
  mode: string;
  /** Games to play. A run with a time limit has 0 until it ends, then the number it played. */
  game_count: number;
  time_limit_s?: number | null;
  /** Seconds spent playing so far, without time the app was closed. */
  time_used_s?: number;
  games_done: number;
  games_failed: number;
  decks: {
    slot: number;
    name: string;
    deck_version_id: number;
    archetype_override?: string | null;
    plan?: DeckPlan | null;
    hints?: DeckHints | null;
  }[];
  rules: Rules;
  seed: number;
  notify: boolean;
  error?: string | null;
  ai_version: string;
  look_ahead?: boolean;
  uses_hints?: boolean;
  engine_version: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  /** Games finished per hour since the run started; null until a game is done and a minute has passed. */
  games_per_hour?: number | null;
  queue_position?: number;
};

export type CardImpact = {
  card: string;
  games_cast: number;
  impact: number;
  low: number;
  high: number;
  verdict?: "helps" | "hurts" | "unclear";
  reliability?: "solid" | "some" | "little";
};

export type CardRow = {
  card: string;
  games_drawn: number;
  wins_when_drawn: number;
  rate_drawn: Rate;
  rate_not_drawn: Rate;
  delta: number;
  games_cast: number;
  rate_cast: Rate;
  low_sample: boolean;
};

export type ComboRow = {
  cards: string[];
  assembled: Rate;
  round: Dist;
  win_rate_assembled: Rate;
  win_rate_not_assembled: Rate;
};

export type Report = {
  games: number;
  players: number;
  decks: string[];
  rough: boolean;
  partial?: boolean;
  seat_note: string | null;
  expected_win_rate: number;
  win_rate: Rate[];
  draw_rate: Rate;
  end_reasons: Record<string, number>;
  win_turn: { all: Dist; by_slot: Dist[] };
  win_type: Record<string, Rate>;
  mulligans: { mean: number | null; keep_7: Rate }[];
  game_length: { mean_rounds: number | null; mean_seconds: number | null };
  elimination_order?: Record<string, Rate>[];
  by_seat?: { table: Rate[][]; first_seat: Rate; first_seat_advantage: number };
  who_eliminates_whom?: Rate[][];
  significance?: {
    a: number;
    b: number;
    diff: number;
    p: number;
    p_holm: number;
    significant: boolean;
    significant_holm: boolean;
  }[];
  blunders?: {
    turns: number;
    counts: Record<string, number>;
    per_100_turns: Record<string, number | null>;
    total_per_100_turns: number | null;
  }[];
  card_win_rate?: CardRow[][];
  card_impact?: CardImpact[][];
  combos?: ComboRow[][];
  games_planned?: number | null;
  games_failed?: number;
};

export class ApiError extends Error {
  status: number;
  detail: unknown;
  constructor(status: number, detail: unknown) {
    super(typeof detail === "string" ? detail : ((detail as { message?: string })?.message ?? `HTTP ${status}`));
    this.status = status;
    this.detail = detail;
  }
}

export async function api<T>(path: string, init?: RequestInit & { json?: unknown }): Promise<T> {
  const { json, ...rest } = init ?? {};
  const res = await fetch(`/api${path}`, {
    credentials: "same-origin",
    ...rest,
    headers: { ...(json !== undefined ? { "Content-Type": "application/json" } : {}), ...(rest.headers ?? {}) },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  // Errors from the proxy or an unhandled server error come back as plain text, not JSON.
  let data: unknown = undefined;
  let parsed = !text;
  if (text) {
    try {
      data = JSON.parse(text);
      parsed = true;
    } catch {
      data = undefined;
    }
  }
  if (!res.ok) {
    if (!parsed) throw new ApiError(res.status, serverErrorMessage(res.status));
    const body = data as { detail?: unknown } | undefined;
    const detail = body?.detail ?? body ?? res.statusText;
    throw new ApiError(
      res.status,
      Array.isArray(detail) ? detail.map((d: { msg?: string }) => d.msg ?? String(d)).join("; ") : detail,
    );
  }
  if (!parsed) throw new ApiError(res.status, "The server sent a reply the app couldn't read. Try again.");
  return data as T;
}

function serverErrorMessage(status: number): string {
  if (status === 502 || status === 503 || status === 504)
    return `The server isn't reachable right now (HTTP ${status}). Try again shortly.`;
  if (status >= 500)
    return `The server hit an error (HTTP ${status}). Try again; if it keeps happening, check the API logs.`;
  return `Request failed (HTTP ${status}).`;
}

export const pct = (x: number, digits = 1) => `${(100 * x).toFixed(digits)}%`;
export const interval = (r: Rate) => `${(100 * r.low).toFixed(1)}–${(100 * r.high).toFixed(1)}%`;
