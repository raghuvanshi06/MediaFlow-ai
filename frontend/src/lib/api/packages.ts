/**
 * Package endpoint types and calls.
 *
 * The workspace payload is flat: `workspace.research`, `workspace.script` and
 * so on, with `null` meaning a section was not generated or its stage failed.
 *
 * Phase 16 replaces these hand-written shapes with types generated from the
 * backend OpenAPI schema.
 */

import { apiRequest, type RequestOptions } from "./client";
import type { Opportunity } from "./opportunities";
import type {
  AnalysisSection,
  ResearchSection,
  ScriptSection,
  SeoSection,
  ThumbnailSection,
  UploadTimeSection,
} from "./sections";

export type PackageFormat = "youtube_long" | "youtube_short" | "reel";

/** Exactly the states the backend persists while a package generates. */
export type PackageStatus =
  | "queued"
  | "researching"
  | "analyzing_opportunity"
  | "writing_script"
  | "creating_thumbnail"
  | "generating_seo"
  | "calculating_upload_time"
  | "completed"
  | "partial"
  | "failed";

export type ArtifactKind =
  | "research"
  | "opportunity"
  | "script"
  | "thumbnail"
  | "seo"
  | "upload_time";

export type ArtifactStatus = "pending" | "generating" | "ready" | "failed";

/** Traces a section back to the model call that produced it. */
export interface ArtifactProvenance {
  version: number;
  source: "ai" | "user";
  agent_name: string | null;
  agent_version: string | null;
  ai_run_id: string | null;
  created_at: string;
}

export interface ArtifactSummary {
  kind: ArtifactKind;
  status: ArtifactStatus;
  /** Structured failure for this section alone; other sections stay usable. */
  error: { code: string; message: string; retryable: boolean } | null;
  provenance: ArtifactProvenance | null;
  version_count: number;
  updated_at: string;
}

export interface ArtifactVersion {
  version: number;
  source: "ai" | "user";
  agent_name: string | null;
  ai_run_id: string | null;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface JobStatus {
  id: string;
  type: string;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  stage: string | null;
  progress: number;
  progress_note: string | null;
  attempts: number;
  max_attempts: number;
  error: Record<string, unknown> | null;
  result: Record<string, unknown> | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface PackageSummary {
  id: string;
  headline: string;
  format: PackageFormat;
  status: PackageStatus;
  starred: boolean;
  news_item_id: string | null;
  job_id: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;
}

/** The workspace payload. Every section is typed and already validated. */
export interface Workspace {
  id: string;
  headline: string;
  format: PackageFormat;
  status: PackageStatus;
  starred: boolean;
  news_item_id: string | null;
  notes: string | null;
  created_at: string;
  updated_at: string;

  job: JobStatus | null;
  artifacts: ArtifactSummary[];

  /** Authoritative scores from the deterministic engine. */
  opportunity: Opportunity | null;

  research: ResearchSection | null;
  /** Opportunity agent output: advisory reasoning, never a persisted score. */
  analysis: AnalysisSection | null;
  script: ScriptSection | null;
  thumbnail: ThumbnailSection | null;
  seo: SeoSection | null;
  upload_time: UploadTimeSection | null;
}

export interface PackageCreated {
  package_id: string;
  job_id: string;
  status: PackageStatus;
  /** True when an existing package was returned instead of a new one. */
  reused: boolean;
}

export interface CreatePackageBody {
  news_item_id?: string;
  headline?: string;
  format?: PackageFormat;
  notes?: string;
  /** Build a new package even if this news item already has one. */
  force_regenerate?: boolean;
}

export interface PackageListResponse {
  items: PackageSummary[];
  total: number;
  limit: number;
  offset: number;
}

export interface PackageQuery {
  limit?: number;
  offset?: number;
  q?: string;
  status?: PackageStatus;
  starred?: boolean;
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

export function createPackage(body: CreatePackageBody, options?: RequestOptions) {
  return apiRequest<PackageCreated>("/packages", {
    ...options,
    method: "POST",
    body,
  });
}

export function getPackage(id: string, options?: RequestOptions) {
  return apiRequest<Workspace>(`/packages/${encodeURIComponent(id)}`, options);
}

/** Lightweight shape for polling while a package generates. */
export function getPackageStatus(id: string, options?: RequestOptions) {
  return apiRequest<{
    package_id: string;
    status: PackageStatus;
    job: JobStatus | null;
    artifacts: ArtifactSummary[];
  }>(`/packages/${encodeURIComponent(id)}/status`, options);
}

export function listPackages(query: PackageQuery = {}, options?: RequestOptions) {
  return apiRequest<PackageListResponse>(
    `/packages${toQueryString(query as Record<string, unknown>)}`,
    options,
  );
}

export function updatePackage(
  id: string,
  body: { headline?: string; notes?: string; starred?: boolean },
  options?: RequestOptions,
) {
  return apiRequest<PackageSummary>(`/packages/${encodeURIComponent(id)}`, {
    ...options,
    method: "PATCH",
    body,
  });
}

/** Soft delete: the package stops appearing, but nothing is destroyed. */
export function deletePackage(id: string, options?: RequestOptions) {
  return apiRequest<void>(`/packages/${encodeURIComponent(id)}`, {
    ...options,
    method: "DELETE",
  });
}

export function listArtifactVersions(
  id: string,
  kind: ArtifactKind,
  options?: RequestOptions,
) {
  return apiRequest<ArtifactVersion[]>(
    `/packages/${encodeURIComponent(id)}/artifacts/${kind}/versions`,
    options,
  );
}

/** Save an edit as a new version. The previous version is kept. */
export function saveArtifact(
  id: string,
  kind: ArtifactKind,
  payload: Record<string, unknown>,
  options?: RequestOptions,
) {
  return apiRequest<ArtifactVersion>(
    `/packages/${encodeURIComponent(id)}/artifacts/${kind}`,
    { ...options, method: "PUT", body: payload },
  );
}

/** Regenerate one section only. Never re-runs the whole package. */
export function regenerateArtifact(
  id: string,
  kind: ArtifactKind,
  options?: RequestOptions,
) {
  return apiRequest<PackageCreated>(
    `/packages/${encodeURIComponent(id)}/artifacts/${kind}/regenerate`,
    { ...options, method: "POST", body: {} },
  );
}

/** The five formats the Export Center serves. */
export type ExportFormat = "md" | "pdf" | "docx" | "txt" | "json";

export const EXPORT_FORMATS: { value: ExportFormat; label: string }[] = [
  { value: "md", label: "Markdown" },
  { value: "pdf", label: "PDF" },
  { value: "docx", label: "DOCX" },
  { value: "txt", label: "Plain text" },
  { value: "json", label: "JSON" },
];

/**
 * The download URL for one package in one format.
 *
 * Same-origin through the BFF, so the browser downloads it directly with the
 * filename the backend sets in Content-Disposition.
 */
export function exportUrl(id: string, format: ExportFormat): string {
  return `/api/v1/packages/${encodeURIComponent(id)}/export?format=${format}`;
}

export function getJob(id: string, options?: RequestOptions) {
  return apiRequest<JobStatus>(`/jobs/${encodeURIComponent(id)}`, options);
}
