"use client";

import type { ReactNode } from "react";
import { useState } from "react";
import { CopyBlock, CopyButton } from "@/components/ui/CopyButton";
import {
  BandDisplay,
  Badge,
  Button,
  Card,
  Field,
  ScoreBar,
  ScoreRing,
  StatusBadge,
  cx,
} from "@/components/ui";
import type { ArtifactKind, ArtifactSummary } from "@/lib/api/packages";
import type { Opportunity } from "@/lib/api/opportunities";
import type {
  AnalysisSection,
  ResearchSection,
  ScriptSection,
  SeoSection,
  ThumbnailSection,
  UploadTimeSection,
} from "@/lib/api/sections";
import { compact, dateTime, duration, percent, relativeTime } from "@/lib/format";
import { TONE_TEXT, competitionTone } from "@/lib/scores";

/**
 * A workspace section: collapsible, copyable, and honest about its own state.
 * A section that failed shows why rather than rendering as empty.
 */
export function WorkspaceSection({
  id,
  title,
  hint,
  artifact,
  copyAll,
  onRegenerate,
  regenerating,
  children,
}: {
  id: string;
  title: string;
  hint?: string;
  artifact?: ArtifactSummary;
  copyAll?: () => string;
  onRegenerate?: (kind: ArtifactKind) => void;
  regenerating?: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(true);
  const failed = artifact?.status === "failed";
  const pending = artifact?.status === "pending" || artifact?.status === "generating";

  return (
    <Card id={id} className="scroll-mt-20" padded={false}>
      <div className="flex flex-wrap items-center gap-3 border-b border-border px-5 py-3.5">
        <button
          type="button"
          onClick={() => setOpen((value) => !value)}
          className="flex min-w-0 flex-1 items-center gap-2 text-left"
          aria-expanded={open}
        >
          <span
            className={cx(
              "text-fg-subtle transition-transform",
              open ? "rotate-90" : "rotate-0",
            )}
            aria-hidden
          >
            ▸
          </span>
          <h2 className="text-sm font-semibold tracking-tight">{title}</h2>
          {artifact ? <StatusBadge status={artifact.status} /> : null}
          {artifact && artifact.version_count > 1 ? (
            <Badge>v{artifact.provenance?.version ?? artifact.version_count}</Badge>
          ) : null}
        </button>

        <div className="flex shrink-0 items-center gap-2">
          {hint ? <span className="text-[11px] text-fg-subtle">{hint}</span> : null}
          {copyAll && !failed && !pending ? (
            <CopyButton value={copyAll} label="Copy section" />
          ) : null}
          {onRegenerate && artifact ? (
            <Button
              size="sm"
              onClick={() => onRegenerate(artifact.kind)}
              loading={regenerating}
            >
              Regenerate
            </Button>
          ) : null}
        </div>
      </div>

      {open ? (
        <div className="p-5">
          {failed ? (
            <FailureNotice artifact={artifact} />
          ) : pending ? (
            <PendingNotice status={artifact.status} />
          ) : (
            children
          )}
        </div>
      ) : null}

      {artifact?.provenance && open && !failed && !pending ? (
        <p className="border-t border-border px-5 py-2 text-[11px] text-fg-subtle">
          {artifact.provenance.source === "user" ? "Edited by you" : "Generated"} by{" "}
          {artifact.provenance.agent_name ?? "agent"} v
          {artifact.provenance.agent_version ?? "?"} ·{" "}
          {relativeTime(artifact.provenance.created_at)}
          {artifact.provenance.ai_run_id
            ? ` · run ${artifact.provenance.ai_run_id.slice(0, 10)}`
            : ""}
        </p>
      ) : null}
    </Card>
  );
}

function FailureNotice({ artifact }: { artifact: ArtifactSummary }) {
  return (
    <div className="rounded-xl border border-danger/30 bg-danger/5 p-4">
      <p className="text-sm font-medium text-danger">
        {artifact.error?.code.replace(/_/g, " ") ?? "This section failed"}
      </p>
      <p className="mt-1 text-sm text-fg-muted">
        {artifact.error?.message ?? "No further detail was recorded."}
      </p>
      <p className="mt-2 text-[11px] text-fg-subtle">
        {artifact.error?.retryable
          ? "This looks retryable — regenerating may succeed."
          : "Regenerating will not help until the underlying cause is fixed."}
      </p>
    </div>
  );
}

function PendingNotice({ status }: { status: string }) {
  return (
    <div className="space-y-2">
      <p className="text-sm text-fg-muted">
        {status === "generating" ? "Generating…" : "Queued."}
      </p>
      <div className="skeleton h-4 w-3/4 rounded" />
      <div className="skeleton h-4 w-1/2 rounded" />
    </div>
  );
}

// --- A. Analysis ------------------------------------------------------------

export function AnalysisPanel({
  opportunity,
  analysis,
  uploadTime,
}: {
  opportunity: Opportunity | null;
  analysis: AnalysisSection | null;
  uploadTime: UploadTimeSection | null;
}) {
  if (!opportunity && !analysis) {
    return (
      <p className="text-sm text-fg-muted">
        No analysis yet. Packages created from a headline rather than a scored news
        item have no engine scores.
      </p>
    );
  }

  return (
    <div className="space-y-5">
      {opportunity ? (
        <>
          <div className="flex flex-wrap items-center gap-5">
            <ScoreRing value={opportunity.opportunity_score} size={84} label="Score" />
            <div className="grid min-w-56 flex-1 gap-3 sm:grid-cols-2">
              <ScoreBar label="Subscriber score" value={opportunity.subscriber_score} />
              <ScoreBar label="Urgency" value={opportunity.urgency} />
              <ScoreBar label="Confidence" value={opportunity.confidence} />
              <ScoreBar label="Viral chance" value={opportunity.viral_chance} />
            </div>
            <div className="rounded-xl border border-border bg-surface-2 px-4 py-3">
              <p className="text-[11px] uppercase tracking-wider text-fg-subtle">
                Competition
              </p>
              <p
                className={cx(
                  "mt-1 text-lg font-semibold",
                  TONE_TEXT[competitionTone(opportunity.competition_verdict)],
                )}
              >
                {opportunity.competition_verdict}
              </p>
              <p className="tabular mt-0.5 text-[11px] text-fg-subtle">
                {opportunity.competition.toFixed(0)}/100 · {opportunity.competition_detail}
              </p>
            </div>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <BandDisplay
              label="Predicted views"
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

          <div className="rounded-xl border border-border bg-surface-2 p-4">
            <p className="text-[11px] uppercase tracking-wider text-fg-subtle">
              Recommended upload window
            </p>
            <p className="mt-1 text-sm font-medium">{opportunity.upload_window.label}</p>
            <p className="tabular mt-0.5 text-[11px] text-fg-subtle">
              {dateTime(opportunity.upload_window.start)} &rarr;{" "}
              {dateTime(opportunity.upload_window.end)}
            </p>
            {uploadTime ? (
              <div className="mt-3 border-t border-border pt-3">
                <p className="text-sm">
                  Agent suggests <strong>{uploadTime.recommended_time}</strong>{" "}
                  <span className="text-fg-subtle">
                    ({uploadTime.confidence.toFixed(0)}% confidence)
                  </span>
                </p>
                <ul className="mt-1.5 space-y-1 text-xs text-fg-muted">
                  {uploadTime.reasons.map((reason) => (
                    <li key={reason}>· {reason}</li>
                  ))}
                </ul>
                <p className="mt-2 text-[11px] text-fg-subtle">{uploadTime.basis}</p>
              </div>
            ) : null}
          </div>

          <div className="rounded-xl border border-border bg-surface-2 p-4">
            <p className="mb-2 text-[11px] uppercase tracking-wider text-fg-subtle">
              Why this score
            </p>
            <div className="space-y-1.5">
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
            </div>
            <p className="mt-3 text-[11px] text-fg-subtle">
              Deterministic scores from profile {opportunity.profile_version}. Estimates
              are bands, not guarantees.
            </p>
          </div>
        </>
      ) : null}

      {analysis ? (
        <div className="rounded-xl border border-border bg-surface-2 p-4">
          <div className="mb-2 flex items-center gap-2">
            <p className="text-[11px] uppercase tracking-wider text-fg-subtle">
              Agent commentary
            </p>
            <Badge>advisory</Badge>
          </div>
          <p className="text-sm text-fg-muted">{analysis.estimate_basis}</p>
          <ul className="mt-2 space-y-1 text-xs text-fg-muted">
            {analysis.reasons.map((reason) => (
              <li key={reason.factor}>
                <span className="font-medium text-fg">{reason.factor}</span> ·{" "}
                {reason.explanation}
              </li>
            ))}
          </ul>
          <p className="mt-2 text-[11px] text-fg-subtle">
            Written by the opportunity agent. It explains; the engine above decides.
          </p>
        </div>
      ) : null}
    </div>
  );
}

// --- B. Research ------------------------------------------------------------

export function ResearchPanel({ research }: { research: ResearchSection }) {
  return (
    <div className="space-y-4">
      <CopyBlock label="Summary" text={research.summary} />
      <CopyBlock label="Why it matters" text={research.importance} />

      {research.timeline.length > 0 ? (
        <ListBlock
          label="Timeline"
          copyText={research.timeline
            .map((entry) => `${entry.when} — ${entry.what}`)
            .join("\n")}
        >
          <ol className="space-y-2">
            {research.timeline.map((entry, index) => (
              <li key={index} className="flex gap-3 text-sm">
                <span className="w-32 shrink-0 text-xs font-medium text-fg-subtle">
                  {entry.when}
                </span>
                <span className="text-fg-muted">{entry.what}</span>
              </li>
            ))}
          </ol>
        </ListBlock>
      ) : null}

      <ListBlock label="Key facts" copyText={research.key_facts.join("\n")}>
        <ul className="space-y-1.5">
          {research.key_facts.map((fact, index) => (
            <li key={index} className="text-sm text-fg-muted">
              · {fact}
            </li>
          ))}
        </ul>
      </ListBlock>

      {research.important_people.length > 0 ? (
        <ListBlock
          label="People"
          copyText={research.important_people
            .map((person) => `${person.name} (${person.role}) — ${person.relevance}`)
            .join("\n")}
        >
          <ul className="space-y-2">
            {research.important_people.map((person) => (
              <li key={person.name} className="text-sm">
                <span className="font-medium">{person.name}</span>{" "}
                <span className="text-xs text-fg-subtle">{person.role}</span>
                <p className="text-fg-muted">{person.relevance}</p>
              </li>
            ))}
          </ul>
        </ListBlock>
      ) : null}

      {research.important_numbers.length > 0 ? (
        <ListBlock
          label="Numbers"
          copyText={research.important_numbers
            .map((entry) => `${entry.label}: ${entry.value} — ${entry.context}`)
            .join("\n")}
        >
          <ul className="grid gap-2 sm:grid-cols-2">
            {research.important_numbers.map((entry) => (
              <li
                key={entry.label}
                className="rounded-lg border border-border bg-surface p-2.5"
              >
                <p className="tabular text-base font-semibold">{entry.value}</p>
                <p className="text-xs font-medium text-fg-muted">{entry.label}</p>
                <p className="mt-0.5 text-[11px] text-fg-subtle">{entry.context}</p>
              </li>
            ))}
          </ul>
        </ListBlock>
      ) : null}

      <ListBlock label="Viewer questions" copyText={research.viewer_questions.join("\n")}>
        <ul className="space-y-1.5">
          {research.viewer_questions.map((question, index) => (
            <li key={index} className="text-sm text-fg-muted">
              · {question}
            </li>
          ))}
        </ul>
      </ListBlock>

      <div className="rounded-xl border border-border bg-surface-2 p-3">
        <p className="mb-2 text-[11px] uppercase tracking-wider text-fg-subtle">
          Sources
        </p>
        {research.sources_unavailable || research.sources.length === 0 ? (
          <p className="text-sm text-warning">
            No verifiable sources were available. The agent reported this rather than
            inventing any.
          </p>
        ) : (
          <ul className="space-y-1.5">
            {research.sources.map((source, index) => (
              <li key={index} className="text-sm">
                {source.url ? (
                  <a
                    href={source.url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-accent hover:underline"
                  >
                    {source.title}
                  </a>
                ) : (
                  <span>{source.title}</span>
                )}
                {source.supplied ? (
                  <Badge className="ml-2">from the story</Badge>
                ) : null}
              </li>
            ))}
          </ul>
        )}
        {research.unresolved_questions.length > 0 ? (
          <div className="mt-3 border-t border-border pt-2.5">
            <p className="text-[11px] uppercase tracking-wider text-fg-subtle">
              Still unknown
            </p>
            <ul className="mt-1 space-y-1">
              {research.unresolved_questions.map((question, index) => (
                <li key={index} className="text-xs text-fg-muted">
                  · {question}
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </div>
  );
}

function ListBlock({
  label,
  copyText,
  children,
}: {
  label: string;
  copyText: string;
  children: ReactNode;
}) {
  return (
    <div className="rounded-xl border border-border bg-surface-2">
      <div className="flex items-center justify-between border-b border-border px-3 py-2">
        <p className="text-[11px] font-medium uppercase tracking-wider text-fg-subtle">
          {label}
        </p>
        <CopyButton value={copyText} />
      </div>
      <div className="px-3 py-2.5">{children}</div>
    </div>
  );
}

// --- C. Script --------------------------------------------------------------

const SCRIPT_ORDER: [keyof ScriptSection, string][] = [
  ["hook", "Hook"],
  ["context", "Context"],
  ["main_story", "Main story"],
  ["why_it_matters", "Why it matters"],
  ["future_impact", "Future impact"],
  ["cta", "Call to action"],
];

export function ScriptPanel({ script }: { script: ScriptSection }) {
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3 text-xs text-fg-subtle">
        <span className="tabular">
          Estimated runtime {duration(script.estimated_duration_seconds)}
        </span>
        <CopyButton value={() => fullScript(script)} label="Copy full script" />
      </div>

      {SCRIPT_ORDER.map(([key, label]) => {
        const block = script[key] as ScriptSection["hook"];
        return (
          <CopyBlock
            key={key}
            label={label}
            text={block.text}
            hint={`${duration(block.target_seconds)}${
              block.retention_note ? ` · ${block.retention_note}` : ""
            }`}
          />
        );
      })}

      {script.b_roll_cues.length > 0 ? (
        <ListBlock label="B-roll cues" copyText={script.b_roll_cues.join("\n")}>
          <ul className="space-y-1">
            {script.b_roll_cues.map((cue, index) => (
              <li key={index} className="text-sm text-fg-muted">
                · {cue}
              </li>
            ))}
          </ul>
        </ListBlock>
      ) : null}

      {script.on_screen_text.length > 0 ? (
        <ListBlock label="On-screen text" copyText={script.on_screen_text.join("\n")}>
          <div className="flex flex-wrap gap-1.5">
            {script.on_screen_text.map((text, index) => (
              <Badge key={index}>{text}</Badge>
            ))}
          </div>
        </ListBlock>
      ) : null}
    </div>
  );
}

export function fullScript(script: ScriptSection): string {
  return SCRIPT_ORDER.map(([key, label]) => {
    const block = script[key] as ScriptSection["hook"];
    return `## ${label} (${duration(block.target_seconds)})\n${block.text}`;
  }).join("\n\n");
}

// --- D. Thumbnail -----------------------------------------------------------

export function ThumbnailPanel({ thumbnail }: { thumbnail: ThumbnailSection }) {
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-[1fr_260px]">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Emotion">{thumbnail.emotion}</Field>
          <Field label="Style">{thumbnail.style}</Field>
          <Field label="Main subject" className="sm:col-span-2">
            {thumbnail.main_subject}
          </Field>
          <Field label="Background" className="sm:col-span-2">
            {thumbnail.background}
          </Field>
          {thumbnail.composition ? (
            <Field label="Composition" className="sm:col-span-2">
              {thumbnail.composition}
            </Field>
          ) : null}
        </div>

        <div className="space-y-3">
          <div className="rounded-xl border border-border bg-surface-2 p-3">
            <div className="mb-2 flex items-center justify-between">
              <p className="text-[11px] uppercase tracking-wider text-fg-subtle">
                Thumbnail text
              </p>
              <CopyButton value={thumbnail.text} />
            </div>
            <p className="text-xl font-black uppercase leading-tight tracking-tight">
              {thumbnail.text}
            </p>
            {thumbnail.alternates.length > 0 ? (
              <ul className="mt-2 space-y-1 border-t border-border pt-2">
                {thumbnail.alternates.map((alternate) => (
                  <li
                    key={alternate}
                    className="flex items-center justify-between gap-2 text-xs text-fg-muted"
                  >
                    <span className="truncate">{alternate}</span>
                    <CopyButton value={alternate} label="Copy" />
                  </li>
                ))}
              </ul>
            ) : null}
          </div>

          <div className="rounded-xl border border-border bg-surface-2 p-3">
            <p className="mb-2 text-[11px] uppercase tracking-wider text-fg-subtle">
              Palette
            </p>
            <div className="flex gap-2">
              {thumbnail.colors.map((color) => (
                <div key={color} className="flex-1 text-center">
                  <div
                    className="h-10 w-full rounded-lg border border-border"
                    style={{ backgroundColor: color }}
                  />
                  <p className="tabular mt-1 text-[10px] text-fg-subtle">{color}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      <CopyBlock label="Why this earns the click" text={thumbnail.ctr_reason} />

      <div className="rounded-xl border border-accent/30 bg-accent/5">
        <div className="flex items-center justify-between gap-2 border-b border-accent/20 px-3 py-2">
          <p className="text-[11px] font-medium uppercase tracking-wider text-accent">
            Image generation prompt
          </p>
          <div className="flex gap-2">
            <CopyButton value={thumbnail.image_prompt} label="Copy prompt" variant="secondary" />
            <Button size="sm" disabled title="Image generation is not part of V1">
              Generate image
            </Button>
          </div>
        </div>
        <p className="whitespace-pre-wrap px-3 py-3 font-mono text-[13px] leading-relaxed">
          {thumbnail.image_prompt}
        </p>
      </div>
    </div>
  );
}

// --- E. SEO -----------------------------------------------------------------

export function SeoPanel({ seo }: { seo: SeoSection }) {
  return (
    <div className="space-y-4">
      <div className="rounded-xl border border-border bg-surface-2">
        <div className="flex items-center justify-between border-b border-border px-3 py-2">
          <p className="text-[11px] font-medium uppercase tracking-wider text-fg-subtle">
            Title
          </p>
          <div className="flex items-center gap-2">
            <span className="tabular text-[11px] text-fg-subtle">
              {seo.title.length}/100
            </span>
            <CopyButton value={seo.title} />
          </div>
        </div>
        <p className="px-3 py-2.5 text-base font-semibold">{seo.title}</p>
        {seo.alternate_titles.length > 0 ? (
          <ul className="space-y-1 border-t border-border px-3 py-2">
            {seo.alternate_titles.map((title) => (
              <li key={title} className="flex items-center justify-between gap-2">
                <span className="truncate text-sm text-fg-muted">{title}</span>
                <CopyButton value={title} label="Copy" />
              </li>
            ))}
          </ul>
        ) : null}
      </div>

      <CopyBlock label="Description" text={seo.description} />

      <div className="grid gap-3 sm:grid-cols-2">
        <ListBlock label="Tags" copyText={seo.tags.join(", ")}>
          <div className="flex flex-wrap gap-1.5">
            {seo.tags.map((tag) => (
              <Badge key={tag}>{tag}</Badge>
            ))}
          </div>
        </ListBlock>
        <ListBlock
          label="Hashtags"
          copyText={seo.hashtags.map((tag) => `#${tag}`).join(" ")}
        >
          <div className="flex flex-wrap gap-1.5">
            {seo.hashtags.map((tag) => (
              <Badge key={tag} variant="accent">
                #{tag}
              </Badge>
            ))}
          </div>
        </ListBlock>
      </div>

      <ListBlock
        label="Keywords"
        copyText={seo.keywords.map((keyword) => keyword.term).join("\n")}
      >
        <ul className="space-y-1.5">
          {seo.keywords.map((keyword) => (
            <li key={keyword.term} className="text-sm">
              <span className="font-medium">{keyword.term}</span>
              <span className="text-fg-subtle"> — {keyword.intent}</span>
            </li>
          ))}
        </ul>
      </ListBlock>
    </div>
  );
}
