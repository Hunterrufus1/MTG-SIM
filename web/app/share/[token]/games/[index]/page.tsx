"use client";

import { useParams } from "next/navigation";
import { PlayLog } from "@/components/games";

export default function Page() {
  const { token, index } = useParams<{ token: string; index: string }>();
  return <PlayLog apiPath={`/share/${token}/games/${index}/log`} backHref={`/share/${token}`} />;
}
