/**
 * Workspace section payloads.
 *
 * These mirror the agent output schemas the backend already validated, so the
 * workspace renders typed data rather than poking at unknown JSON.
 */

export interface TimelineEntry {
  when: string;
  what: string;
}

export interface KeyPerson {
  name: string;
  role: string;
  relevance: string;
}

export interface KeyNumber {
  label: string;
  value: string;
  context: string;
}

export interface ResearchSource {
  title: string;
  url: string | null;
  /** True when the source came from the news item rather than the model. */
  supplied: boolean;
}

export interface ResearchSection {
  headline: string;
  summary: string;
  importance: string;
  timeline: TimelineEntry[];
  key_facts: string[];
  important_people: KeyPerson[];
  important_numbers: KeyNumber[];
  viewer_questions: string[];
  sources: ResearchSource[];
  /** Set when the model had nothing verifiable, so the UI can say so. */
  sources_unavailable: boolean;
  unresolved_questions: string[];
  confidence: number;
}

export interface ScriptBlock {
  text: string;
  target_seconds: number;
  retention_note: string | null;
}

export interface ScriptSection {
  hook: ScriptBlock;
  context: ScriptBlock;
  main_story: ScriptBlock;
  why_it_matters: ScriptBlock;
  future_impact: ScriptBlock;
  cta: ScriptBlock;
  estimated_duration_seconds: number;
  b_roll_cues: string[];
  on_screen_text: string[];
}

export interface ThumbnailSection {
  emotion: string;
  main_subject: string;
  background: string;
  text: string;
  style: string;
  colors: string[];
  ctr_reason: string;
  image_prompt: string;
  composition: string | null;
  alternates: string[];
}

export interface SeoKeyword {
  term: string;
  intent: string;
}

export interface SeoSection {
  title: string;
  alternate_titles: string[];
  description: string;
  tags: string[];
  hashtags: string[];
  keywords: SeoKeyword[];
}

export interface UploadAlternate {
  recommended_time: string;
  why: string;
}

export interface UploadTimeSection {
  recommended_time: string;
  window_start: string;
  window_end: string;
  confidence: number;
  reasons: string[];
  alternates: UploadAlternate[];
  /** What the recommendation was actually derived from. */
  basis: string;
}

export interface AnalysisBand {
  low: number;
  expected: number;
  high: number;
}

export interface AnalysisReason {
  factor: string;
  direction: string;
  explanation: string;
}

/** The opportunity *agent* output: advisory reasoning, not persisted scores. */
export interface AnalysisSection {
  headline: string;
  opportunity_score: number;
  subscriber_score: number;
  urgency: number;
  confidence: number;
  action: string;
  upload_window: {
    starts_in_hours: number;
    ends_in_hours: number;
    rationale: string;
  };
  reasons: AnalysisReason[];
  predicted_views: AnalysisBand;
  predicted_subscribers: AnalysisBand;
  predicted_ctr: number;
  predicted_watch_time: number;
  viral_chance: number;
  competition_verdict: string;
  estimate_basis: string;
}

/** The script sections in reading order, with their display labels. */
export const SCRIPT_BLOCKS: [keyof ScriptSection, string][] = [
  ["hook", "Hook"],
  ["context", "Context"],
  ["main_story", "Main story"],
  ["why_it_matters", "Why it matters"],
  ["future_impact", "Future impact"],
  ["cta", "Call to action"],
];
