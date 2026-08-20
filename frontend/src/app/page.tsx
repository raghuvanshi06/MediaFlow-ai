import { DashboardView } from "@/components/dashboard/DashboardView";
import { ErrorState, PageHeader } from "@/components/ui";
import { getDashboardFeed, getDashboardStats } from "@/lib/api/opportunities";
import { safeServerFetch } from "@/lib/api/server";

// Always live: the dashboard is a status view, never a cached one.
export const dynamic = "force-dynamic";

export default async function DashboardPage() {
  const result = await safeServerFetch(async (options) => {
    const [stats, feed] = await Promise.all([
      getDashboardStats(options),
      getDashboardFeed({ limit: 20 }, options),
    ]);
    return { stats, feed };
  });

  if (result.error !== null) {
    return (
      <>
        <PageHeader title="Dashboard" />
        <ErrorState
          title="The backend is not reachable"
          message={`${result.error} Start it with: uvicorn mediaflow.main:app --host 127.0.0.1 --port 8000`}
        />
      </>
    );
  }

  return <DashboardView stats={result.data.stats} feed={result.data.feed} />;
}
