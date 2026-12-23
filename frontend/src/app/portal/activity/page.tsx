"use client";

import { useQuery } from "@tanstack/react-query";

import { ErrorState, PageHeader, PageSkeleton, Panel } from "@/components/app/primitives";
import { Timeline } from "@/components/app/timeline";
import { api } from "@/lib/api";
import type { TimelineEvent } from "@/types/api";

export default function PortalActivityPage() {
  const q = useQuery({ queryKey: ["portal", "activity"], queryFn: () => api.get<TimelineEvent[]>("portal/activity") });
  if (q.isPending) return <PageSkeleton />;
  if (q.isError) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  return (
    <>
      <PageHeader title="Activity" description="Everything that happened on your policies." />
      <Panel><Timeline events={q.data} showPolicy /></Panel>
    </>
  );
}
