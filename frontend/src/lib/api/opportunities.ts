/**
 * Opportunity and dashboard endpoints.
 *
 * Every number here comes from the deterministic scoring engine, not from a
 * model. The opportunity *agent* output on a package is advisory and lives on
 * the workspace as `analysis`; these are the authoritative scores.
 *
 * Phase 16 replaces these hand-written shapes with types generated from the
 * backend OpenAPI schema.
 */

import { apiRequest, type RequestOptions } from "./client";

/** Low / expected / high. The spread is the uncertainty, not decoration. */
export interface EstimateBand {
  low: number;
  expected: number;
  high: number;
}

export type CompetitionVerdict = "LOW" | "MEDIUM" | "HIGH";

/** The finer five-level value actually stored. */
export type CompetitionDetail =
  | "wide_open"
  | "low"
  | "moderate"
  | "high"
  | "saturated";

export type OpportunityStatus =
  | "new"
  | "shortlisted"
  | "generating"
  | "packaged"
  | "dismissed"
  | "expired";

/** One factor that moved the score, including the ones that argued against it. */
export interface OpportunityReason {
  factor: string;
  direction: "positive" | "negative";
  contribution: number;
  text: string;
}

export interface UploadWindow {
  start: string | null;
  end: string | null;
  /** The sentence a human reads, e.g. "Publish immediately". */
  label: string;
}

export interface Opportunity {
  id: string;
  news_item_id: string;
  headline: string;
  category: string | null;
  source: string | null;
  published_at: string | null;

  /** All 0-100. */
  opportunity_score: number;
  subscriber_score: number;
  urgency: number;
  confidence: number;
  viral_chance: number;

  competition: number;
  competition_verdict: CompetitionVerdict;
  competition_detail: CompetitionDetail;

  predicted_views: EstimateBand;
  predicted_subscribers: EstimateBand;
  /** A ratio between 0 and 1, not a percentage. */
  predicted_ctr: EstimateBand;
  /** Seconds. */
  predicted_watch_time: EstimateBand;

  upload_window: UploadWindow;
  reasons: OpportunityReason[];
  features: Record<string, unknown>;

  status: OpportunityStatus;
  /** Which weight vector produced this score. */
  profile_version: string;
  computed_at: string;
  expires_at: string | null;
}

export interface OpportunityListResponse {
  items: Opportunity[];
  total: number;
  limit: number;
  offset: number;
}

export interface OpportunityQuery {
  limit?: number;
  offset?: number;
  min_score?: number;
  status?: OpportunityStatus;
  category?: string;
  include_expired?: boolean;
}

export interface DashboardCounts {
  news_items: number;
  opportunities: number;
  packages: number;
  packages_completed: number;
  jobs_queued: number;
  jobs_running: number;
}

export interface DashboardStats {
  generated_at: string;
  profile_version: string;
  counts: DashboardCounts;
  top_opportunity: Opportunity | null;
  average_opportunity_score: number;
  totals: {
    predicted_views: EstimateBand;
    predicted_subscribers: EstimateBand;
  };
  ai: {
    provider: string;
    models: Record<string, string>;
    api_key_configured: boolean;
    runs_24h: number;
    failures_24h: number;
  };
}

export interface DashboardFeedItem {
  rank: number;
  opportunity: Opportunity;
}

export interface DashboardFeed {
  generated_at: string;
  items: DashboardFeedItem[];
  total: number;
}

function toQueryString(query: Record<string, unknown>): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== "") {
      params.set(key, String(value));
    }
  }
  const encoded = params.toString();
  return encoded ? `?${encoded}` : "";
}

export function listOpportunities(
  query: OpportunityQuery = {},
  options?: RequestOptions,
) {
  return apiRequest<OpportunityListResponse>(
    `/opportunities${toQueryString(query as Record<string, unknown>)}`,
    options,
  );
}

export function getTopOpportunities(limit = 10, options?: RequestOptions) {
  return apiRequest<OpportunityListResponse>(
    `/opportunities/top?limit=${limit}`,
    options,
  );
}

export function getOpportunity(id: string, options?: RequestOptions) {
  return apiRequest<Opportunity>(
    `/opportunities/${encodeURIComponent(id)}`,
    options,
  );
}

/** Sticky: a later rescore updates numbers but never revives this decision. */
export function dismissOpportunity(id: string, options?: RequestOptions) {
  return apiRequest<Opportunity>(
    `/opportunities/${encodeURIComponent(id)}/dismiss`,
    { ...options, method: "POST", body: {} },
  );
}

/** Recompute every live opportunity. Deterministic; spends no AI quota. */
export function rescoreOpportunities(limit = 200, options?: RequestOptions) {
  return apiRequest<{ scored: number; profile_version: string }>(
    "/opportunities/rescore",
    { ...options, method: "POST", body: { limit } },
  );
}

export function getDashboardStats(options?: RequestOptions) {
  return apiRequest<DashboardStats>("/dashboard/stats", options);
}

export function getDashboardFeed(
  query: { limit?: number; min_score?: number } = {},
  options?: RequestOptions,
) {
  return apiRequest<DashboardFeed>(
    `/dashboard/feed${toQueryString(query as Record<string, unknown>)}`,
    options,
  );
}
