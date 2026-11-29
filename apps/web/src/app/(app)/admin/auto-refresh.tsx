"use client";

import { RefreshCw } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useTransition } from "react";
import { Button } from "@/components/ui/button";

/** Reloads the server-rendered system page every 30 seconds and on demand. */
export function AutoRefresh({ label }: { label: string }) {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  useEffect(() => {
    const timer = setInterval(() => startTransition(() => router.refresh()), 30_000);
    return () => clearInterval(timer);
  }, [router]);
  return (
    <Button size="sm" variant="secondary" busy={pending} onClick={() => startTransition(() => router.refresh())}>
      <RefreshCw className="size-4" />
      {label}
    </Button>
  );
}
