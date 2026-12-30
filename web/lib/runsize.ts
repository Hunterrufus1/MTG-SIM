import type { Run } from "@/lib/api";

/** "40 min" or "2 h 15 min". */
export function duration(minutes: number): string {
  const all = Math.max(1, Math.round(minutes));
  const h = Math.floor(all / 60);
  const m = all % 60;
  if (!h) return `${m} min`;
  return m ? `${h} h ${m} min` : `${h} h`;
}

export const games = (n: number) => `${n.toLocaleString()} ${n === 1 ? "game" : "games"}`;

/** What a run was asked to play: "100 games", or "30 min, 57 games" (the games played so far). */
export function runSize(run: Run): string {
  if (!run.time_limit_s) return games(run.game_count);
  return `${duration(run.time_limit_s / 60)}, ${games(run.games_done + run.games_failed)}`;
}
