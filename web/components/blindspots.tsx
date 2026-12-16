"use client";

import { useEffect, useState } from "react";
import { api, type BlindSpots } from "@/lib/api";
import { Card, ErrorNote } from "@/components/ui";

/** Cards in a deck the simulator's AI can't play, or rarely cast in the deck's past runs. */
export function AiBlindSpots({ deckId, version }: { deckId: number; version: number }) {
  const [spots, setSpots] = useState<BlindSpots | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    api<BlindSpots>(`/decks/${deckId}/ai-blind-spots`).then(setSpots).catch(setError);
  }, [deckId, version]);

  if (error) return <ErrorNote error={error} />;
  if (!spots) return null;
  const none = spots.unplayable.length === 0 && spots.rarely_cast.length === 0;
  return (
    <Card className="space-y-3">
      <h2 className="text-lg font-semibold">Cards the AI struggles with</h2>
      {none ? (
        <p className="text-sm text-ink-2">
          {spots.runs
            ? "None found. The AI can play every card here, and it cast each one it drew often enough."
            : "None of these cards are ones the AI can't play. Run the deck to see which cards it rarely casts."}
        </p>
      ) : (
        <p className="text-sm text-ink-2">
          The simulator&apos;s AI plays these badly, so the deck may do worse here than it would in your hands. Swap
          them for cards with the same job, or keep them and read the results with that in mind.
        </p>
      )}
      {spots.unplayable.length > 0 && (
        <div className="space-y-1">
          <h3 className="text-sm font-semibold">The AI can&apos;t play these</h3>
          <p className="text-xs text-ink-2">
            Forge, the engine behind the simulator, marks them as cards its AI has no sensible way to play. It may leave
            them in hand all game.
          </p>
          <ul className="flex flex-wrap gap-2">
            {spots.unplayable.map((c) => (
              <li key={c} className="break-words rounded-full border border-line px-3 py-1 text-sm">
                {c}
              </li>
            ))}
          </ul>
        </div>
      )}
      {spots.rarely_cast.length > 0 && (
        <div className="space-y-1">
          <h3 className="text-sm font-semibold">The AI rarely casts these</h3>
          <p className="text-xs text-ink-2">
            From this deck&apos;s {spots.runs === 1 ? "last run" : `${spots.runs} runs`}: cards it drew in 10 or more
            games but cast in a quarter of them or fewer. Instants are left out, since holding one up is often right.
          </p>
          <ul className="divide-y divide-line text-sm">
            {spots.rarely_cast.map((r) => (
              <li key={r.card} className="flex flex-wrap items-baseline justify-between gap-x-3 py-2">
                <span className="min-w-0 break-words">{r.card}</span>
                <span className="text-ink-2">
                  cast in {r.games_cast} of {r.games_drawn} games drawn
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </Card>
  );
}
