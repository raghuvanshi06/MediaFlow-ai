import { HistoryView } from "@/components/history/HistoryView";
import { ErrorState, PageHeader } from "@/components/ui";
import { listOpportunities } from "@/lib/api/opportunities";
import { listPackages } from "@/lib/api/packages";
import { safeServerFetch } from "@/lib/api/server";

export const dynamic = "force-dynamic";

export default async function HistoryPage() {
  const result = await safeServerFetch(async (options) => {
    const [packages, opportunities] = await Promise.all([
      listPackages({ limit: 100 }, options),
      listOpportunities({ limit: 100, include_expired: true }, options),
    ]);
    return { packages, opportunities };
  });

  if (result.error !== null) {
    return (
      <>
        <PageHeader title="History" />
        <ErrorState title="The backend is not reachable" message={result.error} />
      </>
    );
  }

  return (
    <HistoryView
      initial={result.data.packages.items}
      opportunities={result.data.opportunities.items}
    />
  );
}
