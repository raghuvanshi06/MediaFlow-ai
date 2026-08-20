import { Suspense } from "react";
import Loading from "./loading";
import { OpportunitiesView } from "@/components/opportunities/OpportunitiesView";
import { ErrorState, PageHeader } from "@/components/ui";
import { listOpportunities } from "@/lib/api/opportunities";
import { safeServerFetch } from "@/lib/api/server";

export const dynamic = "force-dynamic";

export default async function OpportunitiesPage() {
  const result = await safeServerFetch((options) =>
    listOpportunities({ limit: 100 }, options),
  );

  if (result.error !== null) {
    return (
      <>
        <PageHeader title="Opportunities" />
        <ErrorState title="The backend is not reachable" message={result.error} />
      </>
    );
  }

  // useSearchParams needs a suspense boundary during prerender.
  return (
    <Suspense fallback={<Loading />}>
      <OpportunitiesView initial={result.data.items} />
    </Suspense>
  );
}
