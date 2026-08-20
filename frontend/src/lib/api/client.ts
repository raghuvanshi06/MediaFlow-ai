import type {
  ApiErrorBody,
  ErrorCode,
  HealthResponse,
  SystemStatusResponse,
} from "./types";

/**
 * Typed API client.
 *
 * Always calls the same-origin BFF proxy at /api/*, never the backend
 * directly, so no backend configuration is needed in the browser.
 */

/** A failed request, carrying the backend error code the UI switches on. */
export class ApiError extends Error {
  readonly code: ErrorCode;
  readonly status: number;
  readonly retryable: boolean;
  readonly correlationId: string | null;
  readonly details: unknown;

  constructor(status: number, body: ApiErrorBody) {
    super(body.error.message);
    this.name = "ApiError";
    this.status = status;
    this.code = body.error.code;
    this.retryable = body.error.retryable;
    this.correlationId = body.error.correlation_id;
    this.details = body.error.details;
  }
}

function isApiErrorBody(value: unknown): value is ApiErrorBody {
  if (typeof value !== "object" || value === null || !("error" in value)) {
    return false;
  }
  const { error } = value as { error: unknown };
  return typeof error === "object" && error !== null && "code" in error;
}

export interface RequestOptions {
  method?: string;
  body?: unknown;
  signal?: AbortSignal;
  /** Absolute origin, required when calling from a Server Component. */
  baseUrl?: string;
  /** Extra headers. Server-side only; nothing sensitive reaches the browser. */
  headers?: Record<string, string>;
}

export async function apiRequest<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const { method = "GET", body, signal, baseUrl = "" } = options;

  const response = await fetch(`${baseUrl}/api/v1${path}`, {
    method,
    signal,
    cache: "no-store",
    headers: {
      ...(body ? { "content-type": "application/json" } : {}),
      ...(options.headers ?? {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });

  if (response.status === 204) return undefined as T;

  const payload: unknown = await response.json().catch(() => null);

  if (!response.ok) {
    if (isApiErrorBody(payload)) throw new ApiError(response.status, payload);
    // A non-envelope failure means something upstream of the backend broke.
    throw new ApiError(response.status, {
      error: {
        code: "INTERNAL_ERROR",
        message: `Request to ${path} failed with status ${response.status}.`,
        retryable: false,
        correlation_id: response.headers.get("x-request-id"),
        details: null,
      },
    });
  }

  return payload as T;
}

export const api = {
  health: (options?: RequestOptions) =>
    apiRequest<HealthResponse>("/health", options),
  systemStatus: (options?: RequestOptions) =>
    apiRequest<SystemStatusResponse>("/system/status", options),
};
