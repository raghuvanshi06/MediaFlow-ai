import { notFound } from "next/navigation";
import { WorkspaceView } from "@/components/workspace/WorkspaceView";
import { ErrorState } from "@/components/ui";
import { getPackage } from "@/lib/api/packages";
import { safeServerFetch } from "@/lib/api/server";

export const dynamic = "force-dynamic";

export default async function WorkspacePage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const result = await safeServerFetch((options) => getPackage(id, options));

  if (result.error !== null) {
    if (result.error.toLowerCase().includes("not found")) notFound();
    return (
      <div className="mx-auto max-w-3xl py-12">
        <ErrorState title="This package could not load" message={result.error} />
      </div>
    );
  }

  return <WorkspaceView initial={result.data} />;
}
