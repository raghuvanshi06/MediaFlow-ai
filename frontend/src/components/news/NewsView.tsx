"use client";

import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorState,
  PageHeader,
  ScoreBadge,
  SearchInput,
  Select,
  StatusBadge,
  cx,
} from "@/components/ui";
import { getNews, ingestNews, type IngestionResult, type NewsItem } from "@/lib/api/news";
import { listOpportunities, type Opportunity } from "@/lib/api/opportunities";
import { createPackage } from "@/lib/api/packages";
import { relativeTime } from "@/lib/format";

type SortKey = "newest" | "oldest" | "mentions" | "opportunity";

const SORTS: { value: SortKey; label: string }[] = [
  { value: "newest", label: "Newest" },
  { value: "oldest", label: "Oldest" },
  { value: "mentions", label: "Most mentions" },
  { value: "opportunity", label: "Highest opportunity" },
];

const ALL = "__all__";

export function NewsView({
  initialItems,
  initialOpportunities,
}: {
  initialItems: NewsItem[];
  initialOpportunities: Opportunity[];
}) {
  const [items, setItems] = useState(initialItems);
  const [opportunities, setOpportunities] = useState(initialOpportunities);
  const [search, setSearch] = useState("");
  const [source, setSource] = useState<string>(ALL);
  const [category, setCategory] = useState<string>(ALL);
  const [since, setSince] = useState<string>(ALL);
  const [sort, setSort] = useState<SortKey>("newest");

  const [ingesting, setIngesting] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [result, setResult] = useState<IngestionResult | null>(null);
  const [error, setError] = useState<string | null>(null);

  /** Opportunity score per news item, so the table can sort and badge by it. */
  const scoreByNewsItem = useMemo(() => {
    const map = new Map<string, Opportunity>();
    for (const opportunity of opportunities) {
      map.set(opportunity.news_item_id, opportunity);
    }
    return map;
  }, [opportunities]);

  const sources = useMemo(
    () => [...new Set(items.map((item) => item.source))].sort(),
    [items],
  );
  const categories = useMemo(
    () =>
      [...new Set(items.map((item) => item.category).filter((c): c is string => !!c))].sort(),
    [items],
  );

  const visible = useMemo(() => {
    const needle = search.trim().toLowerCase();
    const cutoff =
      since === ALL ? null : Date.now() - Number(since) * 60 * 60 * 1000;

    const filtered = items.filter((item) => {
      if (needle) {
        const haystack = `${item.title} ${item.summary ?? ""}`.toLowerCase();
        if (!haystack.includes(needle)) return false;
      }
      if (source !== ALL && item.source !== source) return false;
      if (category !== ALL && item.category !== category) return false;
      if (cutoff && new Date(item.published_at).getTime() < cutoff) return false;
      return true;
    });

    const score = (item: NewsItem) =>
      scoreByNewsItem.get(item.id)?.opportunity_score ?? -1;
    const published = (item: NewsItem) => new Date(item.published_at).getTime();

    return [...filtered].sort((a, b) => {
      switch (sort) {
        case "oldest":
          return published(a) - published(b);
        case "mentions":
          return b.mention_count - a.mention_count || published(b) - published(a);
        case "opportunity":
          return score(b) - score(a) || published(b) - published(a);
        default:
          return published(b) - published(a);
      }
    });
  }, [items, search, source, category, since, sort, scoreByNewsItem]);

  const reload = async () => {
    setRefreshing(true);
    setError(null);
    try {
      const [news, scored] = await Promise.all([
        getNews({ limit: 100 }),
        listOpportunities({ limit: 100 }),
      ]);
      setItems(news.items);
      setOpportunities(scored.items);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load news.");
    } finally {
      setRefreshing(false);
    }
  };

  const ingest = async () => {
    setIngesting(true);
    setError(null);
    setResult(null);
    try {
      setResult(await ingestNews({ page_size: 25 }));
      await reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Ingestion failed.");
    } finally {
      setIngesting(false);
    }
  };

  return (
    <>
      <PageHeader
        title="News"
        subtitle={`${items.length} ingested ${items.length === 1 ? "story" : "stories"}`}
        actions={
          <>
            <Button onClick={reload} loading={refreshing}>
              Reload
            </Button>
            <Button variant="primary" onClick={ingest} loading={ingesting}>
              {ingesting ? "Ingesting" : "Ingest news"}
            </Button>
          </>
        }
      />

      {error ? (
        <div className="mb-4">
          <ErrorState message={error} onRetry={reload} />
        </div>
      ) : null}

      {result ? (
        <Card className="mb-4 flex flex-wrap items-center gap-x-6 gap-y-2 text-sm">
          <span className="font-medium">Ingestion complete</span>
          <IngestStat label="fetched" value={result.fetched} />
          <IngestStat label="inserted" value={result.inserted} tone="text-success" />
          <IngestStat label="duplicates" value={result.duplicates} />
          <IngestStat
            label="rejected"
            value={result.failed}
            tone={result.failed ? "text-warning" : undefined}
          />
          {result.rejections.length > 0 ? (
            <span className="text-xs text-fg-subtle">
              {result.rejections[0]?.reason.replace(/_/g, " ")}
              {result.rejections.length > 1
                ? ` and ${result.rejections.length - 1} more`
                : ""}
            </span>
          ) : null}
        </Card>
      ) : null}

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <SearchInput
          value={search}
          onChange={setSearch}
          placeholder="Search headlines and summaries"
          className="max-w-xs"
        />
        <Select
          label="Source"
          value={source}
          onChange={setSource}
          options={[
            { value: ALL, label: "All" },
            ...sources.map((name) => ({ value: name, label: name })),
          ]}
        />
        <Select
          label="Category"
          value={category}
          onChange={setCategory}
          options={[
            { value: ALL, label: "All" },
            ...categories.map((name) => ({ value: name, label: name })),
          ]}
        />
        <Select
          label="Published"
          value={since}
          onChange={setSince}
          options={[
            { value: ALL, label: "Any time" },
            { value: "6", label: "Last 6 hours" },
            { value: "24", label: "Last 24 hours" },
            { value: "168", label: "Last 7 days" },
          ]}
        />
        <Select label="Sort" value={sort} onChange={setSort} options={SORTS} />
        {visible.length !== items.length ? (
          <span className="text-xs text-fg-subtle">
            {visible.length} of {items.length}
          </span>
        ) : null}
      </div>

      {items.length === 0 ? (
        <EmptyState
          title="No news ingested yet"
          description="Run an ingestion to pull stories from the configured provider. Duplicates are collapsed automatically."
          action={
            <Button variant="primary" onClick={ingest} loading={ingesting}>
              Ingest news
            </Button>
          }
        />
      ) : visible.length === 0 ? (
        <EmptyState
          title="Nothing matches those filters"
          description="Try a broader search, a different source, or a wider time window."
        />
      ) : (
        <Card padded={false} className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[1100px] text-sm">
              <thead>
                <tr className="border-b border-border text-left text-[11px] uppercase tracking-wider text-fg-subtle">
                  <th className="px-4 py-2.5 font-medium">Headline</th>
                  <th className="px-3 py-2.5 font-medium">Source</th>
                  <th className="px-3 py-2.5 font-medium">Category</th>
                  <th className="px-3 py-2.5 font-medium">Published</th>
                  <th className="px-3 py-2.5 text-right font-medium">Mentions</th>
                  <th className="px-3 py-2.5 text-right font-medium">Outlets</th>
                  <th className="px-3 py-2.5 font-medium">Status</th>
                  <th className="px-3 py-2.5 font-medium">Score</th>
                  <th className="px-4 py-2.5 text-right font-medium">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {visible.map((item) => (
                  <NewsRow
                    key={item.id}
                    item={item}
                    opportunity={scoreByNewsItem.get(item.id)}
                  />
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </>
  );
}

function IngestStat({
  label,
  value,
  tone,
}: {
  label: string;
  value: number;
  tone?: string;
}) {
  return (
    <span className="tabular text-xs text-fg-subtle">
      <span className={cx("font-semibold text-fg", tone)}>{value}</span> {label}
    </span>
  );
}

function NewsRow({
  item,
  opportunity,
}: {
  item: NewsItem;
  opportunity: Opportunity | undefined;
}) {
  const router = useRouter();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const generate = async () => {
    setLoading(true);
    setError(null);
    try {
      const created = await createPackage({ news_item_id: item.id });
      router.push(`/workspace/${created.package_id}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not start generation.");
      setLoading(false);
    }
  };

  return (
    <tr className="transition-colors hover:bg-surface-2">
      <td className="max-w-md px-4 py-3">
        <a
          href={item.source_url}
          target="_blank"
          rel="noreferrer"
          className="line-clamp-2 font-medium text-fg hover:text-accent"
        >
          {item.title}
        </a>
        {error ? <p className="mt-1 text-[11px] text-danger">{error}</p> : null}
      </td>
      <td className="px-3 py-3 text-xs text-fg-muted">{item.source}</td>
      <td className="px-3 py-3">
        {item.category ? <Badge>{item.category}</Badge> : <Dash />}
      </td>
      <td className="px-3 py-3 whitespace-nowrap text-xs text-fg-muted">
        {relativeTime(item.published_at)}
      </td>
      <td className="tabular px-3 py-3 text-right text-xs text-fg-muted">
        {item.mention_count}
      </td>
      <td className="tabular px-3 py-3 text-right text-xs text-fg-muted">
        {item.source_count}
      </td>
      <td className="px-3 py-3">
        <StatusBadge status={item.status} />
      </td>
      <td className="px-3 py-3">
        {opportunity ? <ScoreBadge value={opportunity.opportunity_score} /> : <Dash />}
      </td>
      <td className="px-4 py-3">
        <div className="flex justify-end gap-2">
          {opportunity ? (
            <a href={`/opportunities?focus=${opportunity.id}`}>
              <Button size="sm">Opportunity</Button>
            </a>
          ) : null}
          <Button size="sm" variant="primary" onClick={generate} loading={loading}>
            Generate
          </Button>
        </div>
      </td>
    </tr>
  );
}

function Dash() {
  return <span className="text-xs text-fg-subtle">—</span>;
}
