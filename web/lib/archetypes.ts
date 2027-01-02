// Forge's deck types (its DeckPlan archetypes): what the AI plays a deck for.

export type DeckPlan = { archetype: string; strategies: string[]; combos: string[]; forced: boolean };

export const ARCHETYPES: { id: string; label: string; text: string }[] = [
  { id: "aggro", label: "Aggro", text: "attacks early with cheap creatures" },
  { id: "burn", label: "Burn", text: "points damage spells at opponents" },
  { id: "control", label: "Control", text: "answers threats and wins late" },
  { id: "combo", label: "Combo", text: "puts together a combination that wins" },
  { id: "ramp", label: "Ramp", text: "builds mana fast, then casts big spells" },
  { id: "lands", label: "Lands", text: "plays for value from lands" },
  { id: "midrange", label: "Midrange", text: "good threats and answers, adapts to the table" },
];

export function archetypeLabel(id: string | null | undefined): string {
  return ARCHETYPES.find((a) => a.id === id)?.label ?? (id ? id[0].toUpperCase() + id.slice(1) : "Unknown");
}

/** "Ramp (tokens, tribal)" or "Control (set by you)". */
export function planText(plan: DeckPlan | null | undefined): string | null {
  if (!plan) return null;
  const label = archetypeLabel(plan.archetype);
  if (plan.forced) return `${label} (set by you)`;
  return plan.strategies.length ? `${label} (${plan.strategies.join(", ")})` : label;
}

// Deck themes (at most two), tags on single cards and combos: the deck owner's hints to the AI.

/** `combos`: each the names of the cards (two or more) that win together (missing on runs saved before combos). */
export type DeckHints = { themes: string[]; cards: Record<string, string[]>; combos?: string[][] };

export const MAX_THEMES = 2;
export const MAX_COMBOS = 20;
export const MIN_COMBO_CARDS = 2;
export const MAX_COMBO_CARDS = 10;

/** "Kiki-Jiki, Mirror Breaker + Pestermite". */
export function comboText(combo: string[]): string {
  return combo.join(" + ");
}

/** Whether two combos are the same cards, in any order. */
export function sameCombo(a: string[], b: string[]): boolean {
  return a.length === b.length && a.every((n) => b.includes(n));
}

export const THEMES: { id: string; label: string; text: string }[] = [
  { id: "tokens", label: "Tokens", text: "makes lots of creature tokens" },
  { id: "counters", label: "+1/+1 counters", text: "grows creatures with counters" },
  { id: "reanimator", label: "Reanimator", text: "fills the graveyard and brings creatures back" },
  { id: "storm", label: "Storm", text: "chains many spells in one turn" },
  { id: "voltron", label: "Voltron", text: "suits up one creature with equipment and auras" },
  { id: "aristocrats", label: "Aristocrats", text: "sacrifices creatures for value" },
  { id: "spellslinger", label: "Spellslinger", text: "casts instants and sorceries" },
  { id: "landfall", label: "Landfall", text: "plays extra lands for triggers" },
  { id: "artifacts", label: "Artifacts", text: "builds around artifacts and treasure" },
  { id: "tribal", label: "Tribal", text: "plays creatures that share the commander's type" },
  { id: "stax", label: "Stax", text: "locks opponents out of casting and attacking" },
  { id: "discard", label: "Discard", text: "makes opponents discard" },
  { id: "lifegain", label: "Lifegain", text: "gains life and gets paid for it" },
  { id: "blink", label: "Blink", text: "exiles its own creatures and returns them for their enter triggers" },
  {
    id: "donate",
    label: "Donate",
    text: "gives harmful or spare cards to opponents, like Zedruu or The Beamtown Bullies",
  },
];

export const TAGS: { id: string; label: string; text: string }[] = [
  { id: "cast_early", label: "Cast early", text: "cast it as soon as it can; a land is played before other lands" },
  { id: "key", label: "Key card", text: "worth more, never discarded by choice" },
  { id: "keep", label: "Keep", text: "never discarded by choice" },
  { id: "sacrifice_first", label: "Sacrifice first", text: "the first thing to sacrifice" },
  { id: "blink", label: "Blink this", text: "the first thing the deck's blink spells pick" },
  { id: "no_blink", label: "Don't blink", text: "the deck's blink spells leave it alone" },
  { id: "tutor", label: "Tutor for this", text: "the first card its tutors, fetch lands and other searches take" },
  { id: "donate", label: "Give away", text: "the first card it hands to an opponent, when the deck has a way to" },
  { id: "no_donate", label: "Never give away", text: "the deck's donate cards leave it alone" },
];

/** Tags a card can't have together. */
export const OPPOSITE_TAGS: Record<string, string> = {
  blink: "no_blink",
  no_blink: "blink",
  donate: "no_donate",
  no_donate: "donate",
};

export function themeLabel(id: string): string {
  return THEMES.find((t) => t.id === id)?.label ?? id;
}

export function tagLabel(id: string): string {
  return TAGS.find((t) => t.id === id)?.label ?? id;
}
