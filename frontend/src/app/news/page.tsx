import { NewsView } from "@/components/news/NewsView";
import { ErrorState, PageHeader } from "@/components/ui";
import { getNews } from "@/lib/api/news";
import { listOpportunities } from "@/lib/api/opportunities";
import { safeServerFetch } from "@/lib/api/server";

export const dynamic = "force-dynamic";

export default async function NewsPage() {
  const result = await safeServerFetch(async (options) => {
    const [news, opportunities] = await Promise.all([
      getNews({ limit: 100 }, options),
      listOpportunities({ limit: 100 }, options),
    ]);
    return { news, opportunities };
  });

  if (result.error !== null) {
    return (
      <>
        <PageHeader title="News" />
        <ErrorState title="The backend is not reachable" message={result.error} />
      </>
    );
  }

  return (
    <NewsView
      initialItems={result.data.news.items}
      initialOpportunities={result.data.opportunities.items}
    />
  );
}
