"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { ButtonLink, Card, ErrorNote, useSession } from "@/components/ui";

function Verify() {
  const params = useSearchParams();
  const router = useRouter();
  const { refresh } = useSession();
  const [error, setError] = useState<unknown>(null);
  const done = useRef(false);

  useEffect(() => {
    const token = params.get("token");
    if (!token || done.current) return;
    done.current = true; // the token is single-use; don't send it twice
    api("/auth/verify", { method: "POST", json: { token } })
      .then(async () => {
        await refresh();
        router.replace("/decks");
      })
      .catch(setError);
  }, [params, refresh, router]);

  return (
    <Card className="mx-auto max-w-md space-y-3">
      {error ? (
        <>
          <ErrorNote error={error} />
          <ButtonLink href="/signin">Get a new link</ButtonLink>
        </>
      ) : (
        <p>Signing you in…</p>
      )}
    </Card>
  );
}

export default function VerifyPage() {
  return (
    <Suspense>
      <Verify />
    </Suspense>
  );
}
