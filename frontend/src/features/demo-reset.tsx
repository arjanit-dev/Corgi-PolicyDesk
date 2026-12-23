"use client";

import { useQuery } from "@tanstack/react-query";
import { RotateCcw } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import {
  AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter,
  AlertDialogHeader, AlertDialogTitle, AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { api } from "@/lib/api";

/** Only rendered when the backend reports ENABLE_DEMO_RESET=true (isolated demo environments). */
export function DemoResetButton() {
  const [busy, setBusy] = useState(false);
  const { data } = useQuery({
    queryKey: ["demo-status"],
    queryFn: () => api.get<{ enabled: boolean }>("broker/demo/status"),
    staleTime: Infinity,
  });
  if (!data?.enabled) return null;
  async function reset() {
    setBusy(true);
    try {
      await api.post("broker/demo/reset");
      toast.success("Demo data reset");
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination -- reload drops stale cached data
      window.location.assign("/broker");
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Reset failed");
      setBusy(false);
    }
  }
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <button type="button" disabled={busy}
          className="flex w-full items-center gap-2.5 border-b px-3.5 py-2.5 text-left text-sm text-foreground transition hover:bg-accent disabled:opacity-60">
          <RotateCcw className="size-4 text-muted-foreground" /> Reset demo data
        </button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Reset all demo data?</AlertDialogTitle>
          <AlertDialogDescription>
            Every customer, policy, payment and log in this demo environment is deleted and the fictional seed data
            (including the interview scenario) is recreated. This cannot be undone.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction onClick={reset}>Reset demo</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
