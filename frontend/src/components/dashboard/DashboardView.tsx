"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import {
  BandDisplay,
  Badge,
  Button,
  Card,
  EmptyState,
  PageHeader,
  ScoreBadge,
  ScoreBar,
  ScoreRing,
  SectionHeading,
  Stat,
  cx,
} from "@/components/ui";
import { createPackage } from "@/lib/api/packages";
import type { DashboardFeed, DashboardStats, Opportunity } from "@/lib/api/opportunities";
import { compact, dateTime, integer, percent, relativeTime, score } from "@/lib/format";
import { TONE_TEXT, competitionTone, toneFor } from "@/lib/scores";

export function DashboardView({
  stats,
  feed,
}: {
  stats: DashboardStats;
  feed: DashboardFeed;
}) {
  const top = stats.top_opportunity;

  return (
    <>
      <PageHeader
        title="Dashboard"
        subtitle={`Scored with ${stats.profile_version} · ${dateTime(stats.generated_at)}`}
      />

      {top ? <HeroCard opportunity={top} /> : <NoOpportunities />}

      <div className="mt-6 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <Stat label="News items" value={integer(stats.counts.news_items)} />
        <Stat label="Opportunities" value={integer(stats.counts.opportunities)} />
        <Stat
          label="Packages"
          value={integer(stats.counts.packages)}
          hint={`${stats.counts.packages_completed} completed`}
        />
        <Stat
          label="Avg opportunity"
          value={score(stats.average_opportunity_score)}
          tone={TONE_TEXT[toneFor(stats.average_opportunity_score)]}
          hint="Across the shortlist"
        />
        <AIHealthCard stats={stats} />
      </div>

      <section className="mt-8">
        <SectionHeading
          title="Live opportunity feed"
          hint="Ranked by score, then urgency, then recency"
          actions={
            <Link href="/opportunities">
              <Button size="sm">View all</Button>
            </Link>
          }
        />
        {feed.items.length === 0 ? (
          <NoOpportunities />
        ) : (
          <Card padded={false} className="overflow-hidden">
            <ul className="divide-y divide-border">
              {feed.items.map(({ rank, opportunity }) => (
                <FeedRow key={opportunity.id} rank={rank} opportunity={opportunity} />
              ))}
            </ul>
          </Card>
        )}
      </section>
    </>
  );
}

// --- hero -------------------------------------------------------------------

function HeroCard({ opportunity }: { opportunity: Opportunity }) {
  const views = opportunity.predicted_views;

  return (
    <Card className="relative overflow-hidden">
      <div
        className="pointer-events-none absolute -right-24 -top-24 size-64 rounded-full bg-accent/10 blur-3xl"
        aria-hidden
      />
      <div className="relative flex flex-wrap items-start gap-6">
        <ScoreRing value={opportunity.opportunity_score} size={92} label="Score" />

        <div className="min-w-0 flex-1">
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <Badge variant="accent">Top opportunity</Badge>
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
          </div>

          <h2 className="text-xl font-semibold leading-snug">{opportunity.headline}</h2>
          <p className="mt-1.5 text-xs text-fg-subtle">
            Published {relativeTime(opportunity.published_at)} ·{" "}
            {opportunity.upload_window.label}
          </p>

          <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <BandDisplay
              label="Predicted views"
              low={views.low}
              expected={views.expected}
              high={views.high}
              format={compact}
            />
            <BandDisplay
              label="Subscribers"
              low={opportunity.predicted_subscribers.low}
              expected={opportunity.predicted_subscribers.expected}
              high={opportunity.predicted_subscribers.high}
              format={compact}
            />
            <div className="space-y-3 rounded-xl border border-border bg-surface-2 p-3">
              <ScoreBar label="Urgency" value={opportunity.urgency} />
              <ScoreBar label="Confidence" value={opportunity.confidence} />
            </div>
            <div className="space-y-3 rounded-xl border border-border bg-surface-2 p-3">
              <ScoreBar label="Subscriber pull" value={opportunity.subscriber_score} />
              <ScoreBar label="Viral chance" value={opportunity.viral_chance} />
            </div>
          </div>

          <div className="mt-5 flex flex-wrap items-center gap-2">
            <GeneratePackageButton opportunity={opportunity} />
            <Link href={`/opportunities?focus=${opportunity.id}`}>
              <Button>Details</Button>
            </Link>
            <p className="ml-auto text-[11px] text-fg-subtle">
              Estimates, not guarantees — the band is the uncertainty.
            </p>
          </div>
        </div>
      </div>
    </Card>
  );
}

function AIHealthCard({ stats }: { stats: DashboardStats }) {
  const failing = stats.ai.failures_24h > 0;
  return (
    <div className="rounded-2xl border border-border bg-surface p-4">
      <p className="text-[11px] uppercase tracking-wider text-fg-subtle">AI health</p>
      <p className="mt-1.5 text-sm font-semibold capitalize">{stats.ai.provider}</p>
      <p className="tabular mt-1.5 text-xs text-fg-subtle">
        {stats.ai.runs_24h} runs / 24h ·{" "}
        <span className={cx(failing && "text-danger")}>
          {stats.ai.failures_24h} failed
        </span>
      </p>
      {!stats.ai.api_key_configured ? (
        <p className="mt-2 text-[11px] text-warning">No API key configured</p>
      ) : null}
    </div>
  );
}

// --- feed -------------------------------------------------------------------

function FeedRow({ rank, opportunity }: { rank: number; opportunity: Opportunity }) {
  return (
    <li className="flex items-center gap-4 px-4 py-3 transition-colors hover:bg-surface-2">
      <span className="tabular w-6 shrink-0 text-center text-xs text-fg-subtle">
        {rank}
      </span>

      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-medium">{opportunity.headline}</p>
        <p className="mt-0.5 flex flex-wrap items-center gap-x-2 text-[11px] text-fg-subtle">
          {opportunity.category ? <span>{opportunity.category}</span> : null}
          <span>·</span>
          <span>{relativeTime(opportunity.published_at)}</span>
          <span>·</span>
          <span className={TONE_TEXT[competitionTone(opportunity.competition_verdict)]}>
            {opportunity.competition_verdict} competition
          </span>
        </p>
      </div>

      <div className="hidden shrink-0 items-center gap-4 md:flex">
        <MiniMetric label="Views" value={compact(opportunity.predicted_views.expected)} />
        <MiniMetric label="CTR" value={percent(opportunity.predicted_ctr.expected)} />
        <MiniMetric
          label="Urgency"
          value={opportunity.urgency.toFixed(0)}
          tone={TONE_TEXT[toneFor(opportunity.urgency)]}
        />
      </div>

      <ScoreBadge value={opportunity.opportunity_score} />
      <GeneratePackageButton opportunity={opportunity} size="sm" />
    </li>
  );
}

function MiniMetric({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone?: string;
}) {
  return (
    <div className="text-right">
      <p className="text-[10px] uppercase tracking-wider text-fg-subtle">{label}</p>
      <p className={cx("tabular text-xs font-medium", tone)}>{value}</p>
    </div>
  );
}

/**
 * Opens the workspace for this story.
 *
 * The backend returns the existing package when a story already has one, so
 * this never silently builds a duplicate.
 */
function GeneratePackageButton({
  opportunity,
  size = "md",
}: {
  opportunity: Opportunity;
  size?: "sm" | "md";
}) {
  const router = useRouter();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const open = async () => {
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
    <div className="shrink-0">
      <Button variant="primary" size={size} onClick={open} loading={loading}>
        {loading ? "Opening" : "Generate"}
      </Button>
      {error ? <p className="mt-1 text-[11px] text-danger">{error}</p> : null}
    </div>
  );
}

function NoOpportunities() {
  return (
    <EmptyState
      title="No scored opportunities yet"
      description="Ingest news to populate the opportunity engine. Scoring is deterministic and costs no AI quota."
      action={
        <Link href="/news">
          <Button variant="primary">Go to news</Button>
        </Link>
      }
    />
  );
}
