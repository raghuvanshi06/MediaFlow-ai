/**
 * API contract types.
 *
 * Hand-written for now and kept deliberately small: only the endpoints that
 * exist. Phase 16 replaces this file with types generated from the backend
 * OpenAPI schema, so a backend field change breaks the frontend build.
 * Nothing here should grow beyond what the backend already serves.
 */

/** Matches `ErrorCode` in backend/src/mediaflow/core/errors.py. */
export type ErrorCode =
  | "VALIDATION_ERROR"
  | "NOT_FOUND"
  | "CONFLICT"
  | "NOT_IMPLEMENTED"
  | "AI_QUOTA_EXCEEDED"
  | "AI_RATE_LIMITED"
  | "AI_TIMEOUT"
  | "AI_UNAVAILABLE"
  | "AI_AUTH_ERROR"
  | "AI_SAFETY_BLOCKED"
  | "AI_INVALID_OUTPUT"
  | "AI_INVALID_REQUEST"
  | "NEWS_FETCH_FAILED"
  | "NEWS_SOURCE_NOT_CONFIGURED"
  | "NEWS_SOURCE_UNAVAILABLE"
  | "NEWS_INVALID_RESPONSE"
  | "JOB_FAILED"
  | "CONFIGURATION_ERROR"
  | "INTERNAL_ERROR";

/** The single envelope every non-2xx response uses. */
export interface ApiErrorBody {
  error: {
    code: ErrorCode;
    message: string;
    retryable: boolean;
    correlation_id: string | null;
    details: unknown;
  };
}

export interface HealthResponse {
  status: string;
  version: string;
}

export interface SystemStatusResponse {
  app_env: string;
  timezone: string;
  checked_at: string;
  database: { ok: boolean; url_scheme: string };
  ai: {
    provider: string;
    models: Record<string, string>;
    api_key_configured: boolean;
    grounding_enabled: boolean;
    runs_24h: number;
    failures_24h: number;
  };
  jobs: { queued: number; running: number; failed_24h: number };
  content: {
    news_items: number;
    packages: number;
    last_ingest_at: string | null;
  };
}
