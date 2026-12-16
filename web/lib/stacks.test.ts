import { test } from "node:test";
import assert from "node:assert/strict";
import { stackPermanents, type Look } from "./stacks.ts";

const base: Look = {
  name: "Scute Swarm",
  token: true,
  commander: false,
  stolenFrom: null,
  tapped: false,
  attacking: false,
  pt: "1/1",
  counters: {},
};

function looks(map: Record<number, Partial<Look>>) {
  return (ref: number): Look => ({ ...base, ...map[ref] });
}

test("identical creatures share one chip with every ref", () => {
  const refs = Array.from({ length: 64 }, (_, i) => i + 1);
  const stacks = stackPermanents(refs, looks({}));
  assert.equal(stacks.length, 1);
  assert.equal(stacks[0].ref, 1);
  assert.equal(stacks[0].refs.length, 64);
});

test("any visible difference gets its own chip, in first-seen order", () => {
  const stacks = stackPermanents(
    [1, 2, 3, 4, 5, 6, 7, 8, 9],
    looks({
      2: { tapped: true },
      3: { attacking: true, tapped: true },
      4: { pt: "2/2" },
      5: { counters: { "+1/+1": 1 } },
      6: { stolenFrom: 2 },
      7: { token: false },
      8: { name: "Llanowar Elves" },
      9: { tapped: true },
    }),
  );
  assert.deepEqual(
    stacks.map((s) => s.refs),
    [[1], [2, 9], [3], [4], [5], [6], [7], [8]],
  );
});

test("counter order and zero counters do not split a stack", () => {
  const stacks = stackPermanents(
    [1, 2, 3],
    looks({
      1: { counters: { "+1/+1": 2, shield: 1 } },
      2: { counters: { shield: 1, "+1/+1": 2 } },
      3: { counters: { shield: 1, "+1/+1": 2, stun: 0 } },
    }),
  );
  assert.deepEqual(
    stacks.map((s) => s.refs),
    [[1, 2, 3]],
  );
});

test("commanders never stack", () => {
  const stacks = stackPermanents([1, 2], looks({ 1: { commander: true }, 2: { commander: true } }));
  assert.equal(stacks.length, 2);
});
