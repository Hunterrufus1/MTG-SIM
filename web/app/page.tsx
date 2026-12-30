"use client";

import { ButtonLink, Card } from "@/components/ui";

export default function Home() {
  return (
    <div className="space-y-6">
      <section className="py-4">
        <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">Simulate your Commander pod</h1>
        <p className="mt-3 max-w-2xl text-lg text-ink-2">
          Add 2 or 4 decklists, pick the rules, and let the Forge engine play as many games as you like, or as many as
          fit in the time you have. You get win rates with 95% intervals, win turns, seat effects, how games end, and
          which cards show up in wins.
        </p>
        <div className="mt-5 flex flex-wrap gap-3">
          <ButtonLink href="/decks">Add decks</ButtonLink>
          <ButtonLink href="/runs/new" variant="secondary">
            Start a run
          </ButtonLink>
        </div>
      </section>
      <div className="grid gap-4 sm:grid-cols-3">
        <Card>
          <h2 className="font-semibold">1. Add decks</h2>
          <p className="mt-1 text-sm text-ink-2">Paste a list or import a Moxfield or Archidekt link.</p>
        </Card>
        <Card>
          <h2 className="font-semibold">2. Pick rules and size</h2>
          <p className="mt-1 text-sm text-ink-2">
            Standard or Duel Commander, or set life, commander damage, mulligans and the turn cap yourself.
          </p>
        </Card>
        <Card>
          <h2 className="font-semibold">3. Read the report</h2>
          <p className="mt-1 text-sm text-ink-2">
            Runs play in the background while the app is open, and you get a notification when one finishes. Close the
            app and a run picks up where it left off next time.
          </p>
        </Card>
      </div>
      <p className="text-xs text-muted">
        The AI is Forge&apos;s, so results reflect how Forge plays these decks, not how people would. Small runs are
        rough reads. Everything runs on this computer; your decks and results stay here.
      </p>
    </div>
  );
}
