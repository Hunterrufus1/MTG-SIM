/** What a permanent looks like on the board: two permanents that look the same share one chip. */
export type Look = {
  name: string | null;
  token: boolean;
  commander: boolean;
  /** The owner's seat when someone else controls it, else null. */
  stolenFrom: number | null;
  tapped: boolean;
  attacking: boolean;
  /** Power/toughness as shown ("1/1"), or "" when not shown. */
  pt: string;
  counters: Record<string, number>;
};

/** One chip on the board: the first permanent of a stack and every permanent in it. */
export type Stack = { ref: number; refs: number[] };

function key(look: Look) {
  const counters = Object.entries(look.counters)
    .filter(([, n]) => n > 0)
    .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  return JSON.stringify([
    look.name,
    look.token,
    look.commander,
    look.stolenFrom,
    look.tapped,
    look.attacking,
    look.pt,
    counters,
  ]);
}

/**
 * Stacks permanents that look the same ("Scute Swarm 1/1 ×64"), in the order each look first appears.
 * Commanders never stack, and a permanent that differs in any way (tapped, attacking, its power and
 * toughness, its counters, who owns it) gets its own chip.
 */
export function stackPermanents(refs: number[], lookOf: (ref: number) => Look): Stack[] {
  const stacks: Stack[] = [];
  const byKey = new Map<string, Stack>();
  for (const ref of refs) {
    const look = lookOf(ref);
    if (look.commander) {
      stacks.push({ ref, refs: [ref] });
      continue;
    }
    const k = key(look);
    const found = byKey.get(k);
    if (found) {
      found.refs.push(ref);
    } else {
      const stack = { ref, refs: [ref] };
      byKey.set(k, stack);
      stacks.push(stack);
    }
  }
  return stacks;
}
