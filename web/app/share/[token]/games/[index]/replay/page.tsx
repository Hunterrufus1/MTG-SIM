"use client";

import { useParams } from "next/navigation";
import { Replay } from "@/components/replay";

export default function Page() {
  const { token, index } = useParams<{ token: string; index: string }>();
  return (
    <Replay
      apiPath={`/share/${token}/games/${index}/replay`}
      backHref={`/share/${token}`}
      logHref={`/share/${token}/games/${index}`}
      canShowHands={false}
    />
  );
}
