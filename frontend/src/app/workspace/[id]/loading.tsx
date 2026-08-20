import { Skeleton } from "@/components/ui";

export default function Loading() {
  return (
    <div className="mx-auto max-w-5xl space-y-4">
      <Skeleton className="h-6 w-32" />
      <Skeleton className="h-9 w-3/4" />
      <Skeleton className="h-10 w-96" />
      {Array.from({ length: 4 }, (_, index) => (
        <Skeleton key={index} className="h-44 w-full rounded-2xl" />
      ))}
    </div>
  );
}
