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
import {
  deletePackage,
  listPackages,
  updatePackage,
  type PackageStatus,
  type PackageSummary,
} from "@/lib/api/packages";
import type { Opportunity } from "@/lib/api/opportunities";
import { compact, dateTime, relativeTime, titleCase } from "@/lib/format";

const ALL = "__all__";

const STATUSES: { value: string; label: string }[] = [
  { value: ALL, label: "All" },
  { value: "completed", label: "Completed" },
  { value: "partial", label: "Partial" },
  { value: "failed", label: "Failed" },
  { value: "queued", label: "Queued" },
];

export function HistoryView({
  initial,
  opportunities,
}: {
  initial: PackageSummary[];
  opportunities: Opportunity[];
}) {
  const router = useRouter();
  const [items, setItems] = useState(initial);
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState<string>(ALL);
  const [starredOnly, setStarredOnly] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  /** Engine scores, keyed by the news item a package was built from. */
  const scores = useMemo(() => {
    const map = new Map<string, Opportunity>();
    for (const opportunity of opportunities) {
      map.set(opportunity.news_item_id, opportunity);
    }
    return map;
  }, [opportunities]);

  const visible = useMemo(() => {
    const needle = search.trim().toLowerCase();
    return items.filter((item) => {
      if (needle && !item.headline.toLowerCase().includes(needle)) return false;
      if (status !== ALL && item.status !== status) return false;
      if (starredOnly && !item.starred) return false;
      return true;
    });
  }, [items, search, status, starredOnly]);

  const reload = async () => {
    setBusy(true);
    setError(null);
    try {
      setItems((await listPackages({ limit: 100 })).items);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load history.");
    } finally {
      setBusy(false);
    }
  };

  const toggleStar = async (item: PackageSummary) => {
    const next = !item.starred;
    setItems((current) =>
      current.map((row) => (row.id === item.id ? { ...row, starred: next } : row)),
    );
    try {
      await updatePackage(item.id, { starred: next });
    } catch {
      setItems((current) =>
        current.map((row) =>
          row.id === item.id ? { ...row, starred: item.starred } : row,
        ),
      );
      setError("Could not update the star.");
    }
  };

  const remove = async (item: PackageSummary) => {
    const previous = items;
    setItems((current) => current.filter((row) => row.id !== item.id));
    try {
      await deletePackage(item.id);
    } catch (cause) {
      setItems(previous);
      setError(cause instanceof Error ? cause.message : "Could not delete.");
    }
  };

  return (
    <>
      <PageHeader
        title="History"
        subtitle={`${items.length} generated ${items.length === 1 ? "package" : "packages"}`}
        actions={
          <Button onClick={reload} loading={busy}>
            Reload
          </Button>
        }
      />

      {error ? (
        <div className="mb-4">
          <ErrorState message={error} onRetry={reload} />
        </div>
      ) : null}

      <div className="mb-4 flex flex-wrap items-center gap-2">
        <SearchInput
          value={search}
          onChange={setSearch}
          placeholder="Search headlines"
          className="max-w-xs"
        />
        <Select label="Status" value={status} onChange={setStatus} options={STATUSES} />
        <Button
          size="sm"
          variant={starredOnly ? "primary" : "secondary"}
          onClick={() => setStarredOnly((value) => !value)}
        >
          {starredOnly ? "Starred only" : "All packages"}
        </Button>
        {visible.length !== items.length ? (
          <span className="text-xs text-fg-subtle">
            {visible.length} of {items.length}
          </span>
        ) : null}
      </div>

      {items.length === 0 ? (
        <EmptyState
          title="No packages yet"
          description="Generate one from an opportunity or a news story. Completed packages stay here permanently."
          action={
            <Button variant="primary" onClick={() => router.push("/opportunities")}>
              Browse opportunities
            </Button>
          }
        />
      ) : visible.length === 0 ? (
        <EmptyState
          title="Nothing matches"
          description="Try a different search or status filter."
        />
      ) : (
        <Card padded={false} className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px] text-sm">
              <thead>
                <tr className="border-b border-border text-left text-[11px] uppercase tracking-wider text-fg-subtle">
                  <th className="w-8 px-4 py-2.5" />
                  <th className="px-3 py-2.5 font-medium">Headline</th>
                  <th className="px-3 py-2.5 font-medium">Created</th>
                  <th className="px-3 py-2.5 font-medium">Score</th>
                  <th className="px-3 py-2.5 font-medium">Views band</th>
                  <th className="px-3 py-2.5 font-medium">Status</th>
                  <th className="px-4 py-2.5 text-right font-medium">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {visible.map((item) => {
                  const opportunity = item.news_item_id
                    ? scores.get(item.news_item_id)
                    : undefined;
                  return (
                    <tr key={item.id} className="transition-colors hover:bg-surface-2">
                      <td className="px-4 py-3">
                        <button
                          type="button"
                          onClick={() => toggleStar(item)}
                          aria-label={item.starred ? "Unstar" : "Star"}
                          className={cx(
                            "text-base leading-none transition-colors",
                            item.starred
                              ? "text-warning"
                              : "text-fg-subtle hover:text-fg-muted",
                          )}
                        >
                          {item.starred ? "★" : "☆"}
                        </button>
                      </td>
                      <td className="max-w-md px-3 py-3">
                        <button
                          type="button"
                          onClick={() => router.push(`/workspace/${item.id}`)}
                          className="line-clamp-2 text-left font-medium hover:text-accent"
                        >
                          {item.headline}
                        </button>
                        <span className="mt-0.5 block text-[11px] text-fg-subtle">
                          {titleCase(item.format)}
                        </span>
                      </td>
                      <td className="px-3 py-3 whitespace-nowrap text-xs text-fg-muted">
                        <span title={dateTime(item.created_at)}>
                          {relativeTime(item.created_at)}
                        </span>
                      </td>
                      <td className="px-3 py-3">
                        {opportunity ? (
                          <ScoreBadge value={opportunity.opportunity_score} />
                        ) : (
                          <Badge>manual</Badge>
                        )}
                      </td>
                      <td className="tabular px-3 py-3 whitespace-nowrap text-xs text-fg-muted">
                        {opportunity
                          ? `${compact(opportunity.predicted_views.low)} – ${compact(
                              opportunity.predicted_views.high,
                            )}`
                          : "—"}
                      </td>
                      <td className="px-3 py-3">
                        <StatusBadge status={item.status as PackageStatus} />
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex justify-end gap-2">
                          <Button
                            size="sm"
                            variant="primary"
                            onClick={() => router.push(`/workspace/${item.id}`)}
                          >
                            Open
                          </Button>
                          <Button
                            size="sm"
                            variant="danger"
                            onClick={() => remove(item)}
                          >
                            Delete
                          </Button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </>
  );
}
