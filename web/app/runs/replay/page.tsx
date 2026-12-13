"use client";

import { useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { Replay } from "@/components/replay";
import { links } from "@/lib/links";

function Inner() {
  const q = useSearchParams();
  const id = q.get("id") ?? "";
  const n = q.get("n") ?? "0";
  return (
    <Replay
      key={`${id}/${n}`}
      apiPath={`/runs/${id}/games/${n}/replay`}
      backHref={links.run(id)}
      logHref={links.game(id, n)}
      canShowHands
    />
  );
}

export default function Page() {
  return (
    <Suspense>
      <Inner />
    </Suspense>
  );
}
