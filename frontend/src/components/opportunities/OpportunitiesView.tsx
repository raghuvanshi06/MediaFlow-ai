"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  BandDisplay,
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorState,
  PageHeader,
  ScoreBar,
  ScoreRing,
  SearchInput,
  Select,
  cx,
} from "@/components/ui";
import {
  dismissOpportunity,
  listOpportunities,
  rescoreOpportunities,
  type Opportunity,
} from "@/lib/api/opportunities";
import { createPackage } from "@/lib/api/packages";
import { compact, dateTime, duration, percent, relativeTime } from "@/lib/format";
import { TONE_TEXT, competitionTone } from "@/lib/scores";

type SortKey = "score" | "newest" | "viral" | "urgency";

const SORTS: { value: SortKey; label: string }[] = [
  { value: "score", label: "Highest score" },
  { value: "urgency", label: "Most urgent" },
  { value: "newest", label: "Newest" },
  { value: "viral", label: "Most viral" },
];

const ALL = "__all__";

export function OpportunitiesView({ initial }: { initial: Opportunity[] }) {
  const params = useSearchParams();
  const focusId = params.get("focus");

  const [items, setItems] = useState(initial);
  const [search, setSearch] = useState("");
  const [minScore, setMinScore] = useState("0");
  const [minUrgency, setMinUrgency] = useState("0");
  const [category, setCategory] = useState(ALL);
  const [competition, setCompetition] = useState(ALL);
  const [sort, setSort] = useState<SortKey>("score");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const categories = useMemo(
    () =>
      [
        ...new Set(items.map((item) => item.category).filter((c): c is string => !!c)),
      ].sort(),
    [items],
  );

  const visible = useMemo(() => {
    const needle = search.trim().toLowerCase();
    const filtered = items.filter((item) => {
      if (needle && !item.headline.toLowerCase().includes(needle)) return false;
      if (item.opportunity_score < Number(minScore)) return false;
      if (item.urgency < Number(minUrgency)) return false;
      if (category !== ALL && item.category !== category) return false;
      if (competition !== ALL && item.competition_verdict !== competition) return false;
      return true;
    });

    return [...filtered].sort((a, b) => {
      switch (sort) {
        case "urgency":
          return b.urgency - a.urgency || b.opportunity_score - a.opportunity_score;
        case "newest":
          return (
            new Date(b.published_at ?? 0).getTime() -
            new Date(a.published_at ?? 0).getTime()
          );
        case "viral":
          return b.viral_chance - a.viral_chance;
        default:
          return b.opportunity_score - a.opportunity_score || b.urgency - a.urgency;
      }
    });
  }, [items, search, minScore, minUrgency, category, competition, sort]);

  const reload = async () => {
    setBusy(true);
    setError(null);
    try {
      setItems((await listOpportunities({ limit: 100 })).items);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not load opportunities.");
    } finally {
      setBusy(false);
    }
  };

  const rescore = async () => {
    setBusy(true);
    setError(null);
    try {
      await rescoreOpportunities(200);
      setItems((await listOpportunities({ limit: 100 })).items);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Rescore failed.");
    } finally {
      setBusy(false);
    }
  };

  const onDismiss = async (id: string) => {
    // Optimistic: dismissing is sticky server-side, so a failure is the only
    // reason it would come back.
    const previous = items;
    setItems((current) => current.filter((item) => item.id !== id));
    try {
      await dismissOpportunity(id);
    } catch (cause) {
      setItems(previous);
      setError(cause instanceof Error ? cause.message : "Could not dismiss.");
    }
  };

  return (
    <>
      <PageHeader
        title="Opportunities"
        subtitle="Scored deterministically. Every estimate is a band, not a promise."
        actions={
          <>
            <Button onClick={reload} loading={busy}>
              Reload
            </Button>
            <Button variant="primary" onClick={rescore} loading={busy}>
              Rescore all
            </Button>
          </>
        }
      />

      {error ? (
        <div className="mb-4">
          <ErrorState message={error} onRetry={reload} />
        </div>
      ) : null}

      <div className="mb-5 flex flex-wrap items-center gap-2">
        <SearchInput
          value={search}
          onChange={setSearch}
          placeholder="Search headlines"
          className="max-w-xs"
        />
        <Select
          label="Min score"
          value={minScore}
          onChange={setMinScore}
          options={["0", "20", "40", "60", "80"].map((value) => ({
            value,
            label: value === "0" ? "Any" : `${value}+`,
          }))}
        />
        <Select
          label="Min urgency"
          value={minUrgency}
          onChange={setMinUrgency}
          options={["0", "40", "60", "85"].map((value) => ({
            value,
            label: value === "0" ? "Any" : `${value}+`,
          }))}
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
          label="Competition"
          value={competition}
          onChange={setCompetition}
          options={[
            { value: ALL, label: "All" },
            { value: "LOW", label: "Low" },
            { value: "MEDIUM", label: "Medium" },
            { value: "HIGH", label: "High" },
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
          title="No opportunities scored yet"
          description="Ingest news first. Scoring runs automatically afterwards and costs no AI quota."
        />
      ) : visible.length === 0 ? (
        <EmptyState
          title="Nothing matches those filters"
          description="Lower the minimum score, or widen the category and competition filters."
        />
      ) : (
        <div className="grid gap-4 xl:grid-cols-2">
          {visible.map((opportunity) => (
            <OpportunityCard
              key={opportunity.id}
              opportunity={opportunity}
              focused={opportunity.id === focusId}
              onDismiss={onDismiss}
            />
          ))}
        </div>
      )}
    </>
  );
}

function OpportunityCard({
  opportunity,
  focused,
  onDismiss,
}: {
  opportunity: Opportunity;
  focused: boolean;
  onDismiss: (id: string) => void;
}) {
  const router = useRouter();
  const [expanded, setExpanded] = useState(focused);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (focused) ref.current?.scrollIntoView({ block: "center" });
  }, [focused]);

  const generate = async () => {
    setLoading(true);
    setError(null);
    try {
      const created = await createPackage({ news_item_id: opportunity.news_item_id });
      router.push(`/workspace/${created.package_id}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not start generation.");
      setLoading(false);
    }
  };

  return (
    <Card
      className={cx(
        "transition-colors",
        focused && "border-accent/50 ring-1 ring-accent/20",
      )}
    >
      <div ref={ref} className="flex gap-4">
        <ScoreRing value={opportunity.opportunity_score} label="Score" />

        <div className="min-w-0 flex-1">
          <div className="mb-1.5 flex flex-wrap items-center gap-1.5">
            {opportunity.category ? <Badge>{opportunity.category}</Badge> : null}
            <Badge
              variant={
                opportunity.competition_verdict === "LOW"
                  ? "success"
                  : opportunity.competition_verdict === "MEDIUM"
                    ? "warning"
                    : "danger"
              }
            >
              {opportunity.competition_verdict} competition
            </Badge>
            {opportunity.viral_chance >= 15 ? (
              <Badge variant="accent">
                {opportunity.viral_chance.toFixed(0)}% viral chance
              </Badge>
            ) : null}
          </div>

          <h3 className="text-base font-semibold leading-snug">{opportunity.headline}</h3>
          <p className="mt-1 text-[11px] text-fg-subtle">
            Published {relativeTime(opportunity.published_at)}
          </p>
        </div>
      </div>

      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <div className="space-y-3 rounded-xl border border-border bg-surface-2 p-3">
          <ScoreBar label="Urgency" value={opportunity.urgency} />
          <ScoreBar label="Confidence" value={opportunity.confidence} />
          <ScoreBar label="Subscriber pull" value={opportunity.subscriber_score} />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <BandDisplay
            label="Views"
            low={opportunity.predicted_views.low}
            expected={opportunity.predicted_views.expected}
            high={opportunity.predicted_views.high}
            format={compact}
          />
          <BandDisplay
            label="Subscribers"
            low={opportunity.predicted_subscribers.low}
            expected={opportunity.predicted_subscribers.expected}
            high={opportunity.predicted_subscribers.high}
            format={compact}
          />
          <BandDisplay
            label="CTR"
            low={opportunity.predicted_ctr.low}
            expected={opportunity.predicted_ctr.expected}
            high={opportunity.predicted_ctr.high}
            format={(value) => percent(value)}
          />
          <BandDisplay
            label="Watch time"
            low={opportunity.predicted_watch_time.low}
            expected={opportunity.predicted_watch_time.expected}
            high={opportunity.predicted_watch_time.high}
            format={duration}
          />
        </div>
      </div>

      <div className="mt-3 rounded-xl border border-border bg-surface-2 px-3 py-2.5">
        <p className="text-[11px] uppercase tracking-wider text-fg-subtle">
          Upload window
        </p>
        <p className="mt-1 text-sm">{opportunity.upload_window.label}</p>
        <p className="tabular mt-0.5 text-[11px] text-fg-subtle">
          {dateTime(opportunity.upload_window.start)} &rarr;{" "}
          {dateTime(opportunity.upload_window.end)}
        </p>
      </div>

      {expanded ? (
        <div className="mt-3 space-y-1.5 rounded-xl border border-border bg-surface-2 p-3">
          <p className="text-[11px] uppercase tracking-wider text-fg-subtle">
            Why this score
          </p>
          {opportunity.reasons.map((reason) => (
            <div key={reason.factor} className="flex gap-2 text-xs">
              <span
                className={cx(
                  "tabular w-12 shrink-0 text-right font-medium",
                  reason.direction === "negative" ? "text-danger" : "text-success",
                )}
              >
                {reason.contribution > 0 ? "+" : ""}
                {reason.contribution.toFixed(3)}
              </span>
              <span className="text-fg-muted">{reason.text}</span>
            </div>
          ))}
          <p className="pt-1 text-[11px] text-fg-subtle">
            Profile {opportunity.profile_version} · computed{" "}
            {relativeTime(opportunity.computed_at)} ·{" "}
            <span className={TONE_TEXT[competitionTone(opportunity.competition_verdict)]}>
              competition {opportunity.competition.toFixed(0)}/100
            </span>
          </p>
        </div>
      ) : null}

      {error ? <p className="mt-2 text-xs text-danger">{error}</p> : null}

      <div className="mt-4 flex flex-wrap gap-2">
        <Button variant="primary" onClick={generate} loading={loading}>
          Generate package
        </Button>
        <Button onClick={() => setExpanded((value) => !value)}>
          {expanded ? "Hide details" : "Details"}
        </Button>
        <Button variant="danger" onClick={() => onDismiss(opportunity.id)}>
          Dismiss
        </Button>
      </div>
    </Card>
  );
}
