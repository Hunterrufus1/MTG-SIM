"use client";

import { useParams } from "next/navigation";
import { PlayLog } from "@/components/games";
import { RequireUser } from "@/components/ui";

export default function Page() {
  const { id, index } = useParams<{ id: string; index: string }>();
  return (
    <RequireUser>
      <PlayLog apiPath={`/runs/${id}/games/${index}/log`} backHref={`/runs/${id}`} />
    </RequireUser>
  );
}
