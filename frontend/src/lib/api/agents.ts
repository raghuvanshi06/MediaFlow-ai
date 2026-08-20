/**
 * Agent endpoint types and calls.
 *
 * Minimal on purpose: enough to drive the agents from the frontend, no UI.
 * Phase 16 replaces these hand-written shapes with types generated from the
 * backend OpenAPI schema.
 */

import { apiRequest, type RequestOptions } from "./client";

export type AgentName =
  | "research"
  | "opportunity"
  | "script"
  | "thumbnail"
  | "seo"
  | "upload_recommendation";

export interface AgentInfo {
  name: AgentName;
  description: string;
  role: "fast" | "quality" | "creative" | "grounded";
  version: string;
  output_schema: string;
  max_repair_attempts: number;
}

/** How a run went. `repair_attempts > 0` means the output needed correcting. */
export interface RunMeta {
  agent: AgentName;
  version: string;
  provider: string;
  model: string;
  role: string;
  transport_attempts: number;
  repair_attempts: number;
  latency_ms: number;
  input_tokens: number | null;
  output_tokens: number | null;
  ai_run_ids: string[];
}

export interface AgentRunResponse<TOutput> {
  meta: RunMeta;
  output: TOutput;
}

export interface RunOptions {
  temperature?: number;
  max_repair_attempts?: number;
  job_id?: string;
  package_id?: string;
}

/** Endpoint paths differ from agent names only for upload_recommendation. */
const AGENT_PATHS: Record<AgentName, string> = {
  research: "research",
  opportunity: "opportunity",
  script: "script",
  thumbnail: "thumbnail",
  seo: "seo",
  upload_recommendation: "upload-recommendation",
};

export function listAgents(options?: RequestOptions) {
  return apiRequest<{ items: AgentInfo[] }>("/agents", options);
}

/**
 * Run one agent. `TOutput` is supplied by the caller until generated types
 * land; the backend has already validated the shape it returns.
 */
export function runAgent<TOutput, TInput = Record<string, unknown>>(
  agent: AgentName,
  inputs: TInput,
  runOptions?: RunOptions,
  options?: RequestOptions,
) {
  return apiRequest<AgentRunResponse<TOutput>>(`/agents/${AGENT_PATHS[agent]}`, {
    ...options,
    method: "POST",
    body: { inputs, options: runOptions },
  });
}
