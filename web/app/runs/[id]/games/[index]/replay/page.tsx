"use client";

import { useParams } from "next/navigation";
import { Replay } from "@/components/replay";
import { RequireUser } from "@/components/ui";

export default function Page() {
  const { id, index } = useParams<{ id: string; index: string }>();
  return (
    <RequireUser>
      <Replay
        apiPath={`/runs/${id}/games/${index}/replay`}
        backHref={`/runs/${id}`}
        logHref={`/runs/${id}/games/${index}`}
        canShowHands
      />
    </RequireUser>
  );
}
