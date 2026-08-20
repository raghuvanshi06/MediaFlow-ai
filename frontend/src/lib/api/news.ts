/**
 * News endpoint types and calls.
 *
 * The browser never talks to NewsAPI. Every request goes
 * frontend → Next BFF → FastAPI → NewsSource → NewsAPI, so no provider
 * credential exists on this side at all.
 *
 * Minimal on purpose; the News UI comes later.
 */

import { apiRequest, type RequestOptions } from "./client";

export interface NewsItem {
  id: string;
  title: string;
  summary: string | null;
  source: string;
  source_url: string;
  published_at: string;
  image_url: string | null;
  author: string | null;
  category: string | null;
  language: string;
  /** Derived server-side: "active" or "archived". */
  status: string;
  /** How many outlets are carrying this story. */
  source_count: number;
  /** Total ingested items in the cluster. */
  mention_count: number;
  created_at: string;
}

export interface NewsListResponse {
  items: NewsItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface NewsSourceInfo {
  id: string;
  name: string;
  kind: string;
  category: string | null;
  enabled: boolean;
  last_fetched_at: string | null;
  last_status: string | null;
}

/** A story ingestion rejected, with the reason. */
export interface RejectedStory {
  reason: string;
  title: string | null;
  url: string | null;
}

export interface IngestionResult {
  source: string;
  kind: string;
  fetched: number;
  normalized: number;
  inserted: number;
  duplicates: number;
  failed: number;
  rejections: RejectedStory[];
  inserted_ids: string[];
  duration_ms: number;
}

export interface NewsQuery {
  limit?: number;
  offset?: number;
  source?: string;
  search?: string;
  published_after?: string;
  published_before?: string;
}

/** Matches the backend bounds; the server validates these regardless. */
export interface IngestRequest {
  query?: string;
  country?: string;
  language?: string;
  category?: string;
  page_size?: number;
}

function toQueryString(query: NewsQuery): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query)) {
    if (value !== undefined && value !== null && value !== "") {
      params.set(key, String(value));
    }
  }
  const encoded = params.toString();
  return encoded ? `?${encoded}` : "";
}

export function getNews(query: NewsQuery = {}, options?: RequestOptions) {
  return apiRequest<NewsListResponse>(`/news${toQueryString(query)}`, options);
}

export function getNewsItem(id: string, options?: RequestOptions) {
  return apiRequest<NewsItem>(`/news/${encodeURIComponent(id)}`, options);
}

export function ingestNews(body: IngestRequest = {}, options?: RequestOptions) {
  return apiRequest<IngestionResult>("/news/ingest", {
    ...options,
    method: "POST",
    body,
  });
}

export function getNewsSources(options?: RequestOptions) {
  return apiRequest<{ items: NewsSourceInfo[] }>("/sources", options);
}
