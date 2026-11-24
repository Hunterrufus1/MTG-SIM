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
