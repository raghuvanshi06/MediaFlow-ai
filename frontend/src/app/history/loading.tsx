import { Skeleton } from "@/components/ui";

export default function Loading() {
  return (
    <div className="space-y-4">
      <Skeleton className="h-9 w-40" />
      <Skeleton className="h-9 w-full max-w-3xl" />
      <Skeleton className="h-[420px] w-full rounded-2xl" />
    </div>
  );
}
