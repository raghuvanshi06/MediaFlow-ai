"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";
import { CopyButton } from "@/components/ui/CopyButton";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorState,
  StatusBadge,
  cx,
} from "@/components/ui";
import {
  AnalysisPanel,
  ResearchPanel,
  ScriptPanel,
  SeoPanel,
  ThumbnailPanel,
  WorkspaceSection,
  fullScript,
} from "@/components/workspace/sections";
import {
  EXPORT_FORMATS,
  deletePackage,
  exportUrl,
  getPackage,
  regenerateArtifact,
  type ArtifactKind,
  type ArtifactSummary,
  type Workspace,
} from "@/lib/api/packages";
import { dateTime, duration, percent, relativeTime, titleCase } from "@/lib/format";

/** Statuses that mean generation is still moving. */
const IN_FLIGHT = new Set([
  "queued",
  "researching",
  "analyzing_opportunity",
  "writing_script",
  "creating_thumbnail",
  "generating_seo",
  "calculating_upload_time",
]);

const POLL_MS = 2000;

const NAV: { id: string; label: string }[] = [
  { id: "analysis", label: "Analysis" },
  { id: "research", label: "Research" },
  { id: "script", label: "Script" },
  { id: "thumbnail", label: "Thumbnail" },
  { id: "seo", label: "SEO" },
];

export function WorkspaceView({ initial }: { initial: Workspace }) {
  const router = useRouter();
  const [workspace, setWorkspace] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [regenerating, setRegenerating] = useState<ArtifactKind | null>(null);
  const [deleting, setDeleting] = useState(false);

  const generating = IN_FLIGHT.has(workspace.status);

  const refresh = useCallback(async () => {
    try {
      setWorkspace(await getPackage(initial.id));
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Could not refresh.");
    }
  }, [initial.id]);

  // Poll only while something is actually running; stop as soon as it settles.
  useEffect(() => {
    if (!generating && regenerating === null) return;
    const timer = setInterval(() => void refresh(), POLL_MS);
    return () => clearInterval(timer);
  }, [generating, regenerating, refresh]);

  // Clear the regenerating flag once the artifact reports itself ready again.
  useEffect(() => {
    if (!regenerating) return;
    const artifact = workspace.artifacts.find((item) => item.kind === regenerating);
    if (artifact && artifact.status !== "generating" && artifact.status !== "pending") {
      setRegenerating(null);
    }
  }, [workspace, regenerating]);

  const byKind = useMemo(() => {
    const map = new Map<ArtifactKind, ArtifactSummary>();
    for (const artifact of workspace.artifacts) map.set(artifact.kind, artifact);
    return map;
  }, [workspace.artifacts]);

  const regenerate = async (kind: ArtifactKind) => {
    setRegenerating(kind);
    setError(null);
    try {
      await regenerateArtifact(workspace.id, kind);
      await refresh();
    } catch (cause) {
      setRegenerating(null);
      setError(cause instanceof Error ? cause.message : "Could not regenerate.");
    }
  };

  const remove = async () => {
    setDeleting(true);
    try {
      await deletePackage(workspace.id);
      router.push("/history");
    } catch (cause) {
      setDeleting(false);
      setError(cause instanceof Error ? cause.message : "Could not delete.");
    }
  };

  const copyAll = () => buildFullPackage(workspace);

  return (
    <div className="mx-auto max-w-5xl">
      <header className="mb-6">
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <StatusBadge status={workspace.status} />
          <Badge>{titleCase(workspace.format)}</Badge>
          {workspace.status === "partial" ? (
            <span className="text-[11px] text-warning">
              Some sections failed — the rest are complete and usable.
            </span>
          ) : null}
        </div>

        <h1 className="text-2xl font-semibold leading-snug tracking-tight">
          {workspace.headline}
        </h1>
        <p className="mt-1.5 text-xs text-fg-subtle">
          Created {dateTime(workspace.created_at)} · updated{" "}
          {relativeTime(workspace.updated_at)}
          {workspace.job ? ` · job ${workspace.job.status}` : ""}
        </p>

        <div className="mt-4 flex flex-wrap items-center gap-2">
          <CopyButton value={copyAll} label="Copy all" variant="primary" size="md" />
          <ExportMenu packageId={workspace.id} />
          <Button onClick={refresh}>Refresh</Button>
          <Button variant="danger" onClick={remove} loading={deleting}>
            Delete
          </Button>
          <Link href="/history" className="ml-auto">
            <Button variant="ghost">Back to history</Button>
          </Link>
        </div>
      </header>

      {generating ? <GenerationProgress workspace={workspace} /> : null}

      {error ? (
        <div className="mb-4">
          <ErrorState message={error} onRetry={refresh} />
        </div>
      ) : null}

      <nav className="mb-5 flex flex-wrap gap-1.5">
        {NAV.map((item) => (
          <a
            key={item.id}
            href={`#${item.id}`}
            className="rounded-lg border border-border bg-surface-2 px-2.5 py-1 text-xs text-fg-muted transition-colors hover:bg-surface-3 hover:text-fg"
          >
            {item.label}
          </a>
        ))}
      </nav>

      <div className="space-y-4">
        <WorkspaceSection
          id="analysis"
          title="Analysis"
          hint="Engine scores · agent commentary"
          artifact={byKind.get("opportunity")}
          onRegenerate={regenerate}
          regenerating={regenerating === "opportunity"}
        >
          <AnalysisPanel
            opportunity={workspace.opportunity}
            analysis={workspace.analysis}
            uploadTime={workspace.upload_time}
          />
        </WorkspaceSection>

        <WorkspaceSection
          id="research"
          title="Research"
          artifact={byKind.get("research")}
          copyAll={workspace.research ? () => researchText(workspace) : undefined}
          onRegenerate={regenerate}
          regenerating={regenerating === "research"}
        >
          {workspace.research ? (
            <ResearchPanel research={workspace.research} />
          ) : (
            <NotGenerated />
          )}
        </WorkspaceSection>

        <WorkspaceSection
          id="script"
          title="Script"
          hint={
            workspace.script
              ? `Runtime ${duration(workspace.script.estimated_duration_seconds)}`
              : undefined
          }
          artifact={byKind.get("script")}
          copyAll={workspace.script ? () => fullScript(workspace.script!) : undefined}
          onRegenerate={regenerate}
          regenerating={regenerating === "script"}
        >
          {workspace.script ? (
            <ScriptPanel script={workspace.script} />
          ) : (
            <NotGenerated />
          )}
        </WorkspaceSection>

        <WorkspaceSection
          id="thumbnail"
          title="Thumbnail concept"
          artifact={byKind.get("thumbnail")}
          copyAll={
            workspace.thumbnail ? () => workspace.thumbnail!.image_prompt : undefined
          }
          onRegenerate={regenerate}
          regenerating={regenerating === "thumbnail"}
        >
          {workspace.thumbnail ? (
            <ThumbnailPanel thumbnail={workspace.thumbnail} />
          ) : (
            <NotGenerated />
          )}
        </WorkspaceSection>

        <WorkspaceSection
          id="seo"
          title="SEO and titles"
          artifact={byKind.get("seo")}
          copyAll={workspace.seo ? () => seoText(workspace) : undefined}
          onRegenerate={regenerate}
          regenerating={regenerating === "seo"}
        >
          {workspace.seo ? <SeoPanel seo={workspace.seo} /> : <NotGenerated />}
        </WorkspaceSection>

        <WorkspaceSection
          id="upload"
          title="Upload recommendation"
          artifact={byKind.get("upload_time")}
          copyAll={
            workspace.upload_time
              ? () => uploadText(workspace)
              : undefined
          }
          onRegenerate={regenerate}
          regenerating={regenerating === "upload_time"}
        >
          {workspace.upload_time ? (
            <UploadPanel workspace={workspace} />
          ) : (
            <NotGenerated />
          )}
        </WorkspaceSection>
      </div>
    </div>
  );
}

function GenerationProgress({ workspace }: { workspace: Workspace }) {
  const progress = Math.round((workspace.job?.progress ?? 0) * 100);
  return (
    <Card className="mb-5">
      <div className="flex items-center justify-between gap-4">
        <div>
          <p className="text-sm font-medium">
            Generating · {titleCase(workspace.status)}
          </p>
          <p className="mt-0.5 text-xs text-fg-subtle">
            Sections appear as each stage completes. You can start reading now.
          </p>
        </div>
        <span className="tabular text-sm font-semibold text-accent">{progress}%</span>
      </div>
      <div className="mt-3 h-1 overflow-hidden rounded-full bg-surface-3">
        <div
          className="h-full rounded-full bg-accent transition-[width] duration-500"
          style={{ width: `${progress}%` }}
        />
      </div>
    </Card>
  );
}

function UploadPanel({ workspace }: { workspace: Workspace }) {
  const upload = workspace.upload_time!;
  return (
    <div className="space-y-3">
      <div className="rounded-xl border border-border bg-surface-2 p-4">
        <p className="text-[11px] uppercase tracking-wider text-fg-subtle">
          Recommended time
        </p>
        <p className="mt-1 text-lg font-semibold">{upload.recommended_time}</p>
        <p className="mt-0.5 text-xs text-fg-subtle">
          Window {upload.window_start} &rarr; {upload.window_end} ·{" "}
          {upload.confidence.toFixed(0)}% confidence
        </p>
      </div>
      <ul className="space-y-1.5">
        {upload.reasons.map((reason) => (
          <li key={reason} className="text-sm text-fg-muted">
            · {reason}
          </li>
        ))}
      </ul>
      {upload.alternates.length > 0 ? (
        <div className="rounded-xl border border-border bg-surface-2 p-3">
          <p className="mb-1.5 text-[11px] uppercase tracking-wider text-fg-subtle">
            Alternatives
          </p>
          <ul className="space-y-1">
            {upload.alternates.map((alternate) => (
              <li key={alternate.recommended_time} className="text-sm">
                <span className="font-medium">{alternate.recommended_time}</span>
                <span className="text-fg-subtle"> — {alternate.why}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <p className="text-[11px] text-fg-subtle">{upload.basis}</p>
    </div>
  );
}

/**
 * Export Center.
 *
 * Each entry is a plain download link, so the browser saves the file with the
 * name the backend chose rather than the app buffering it in memory.
 */
function ExportMenu({ packageId }: { packageId: string }) {
  const [open, setOpen] = useState(false);

  // Any click outside, or Escape, closes the menu.
  useEffect(() => {
    if (!open) return;
    const close = () => setOpen(false);
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    window.addEventListener("click", close);
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("click", close);
      window.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div className="relative" onClick={(event) => event.stopPropagation()}>
      <Button onClick={() => setOpen((value) => !value)} aria-expanded={open}>
        Export
      </Button>
      {open ? (
        <div
          role="menu"
          className="absolute left-0 top-full z-20 mt-1 w-44 overflow-hidden rounded-xl border border-border bg-surface shadow-xl"
        >
          {EXPORT_FORMATS.map((format) => (
            <a
              key={format.value}
              role="menuitem"
              href={exportUrl(packageId, format.value)}
              download
              className="flex items-center justify-between px-3 py-2 text-sm text-fg-muted transition-colors hover:bg-surface-2 hover:text-fg"
              onClick={() => setOpen(false)}
            >
              {format.label}
              <span className="text-[10px] uppercase text-fg-subtle">
                .{format.value}
              </span>
            </a>
          ))}
          <p className="border-t border-border px-3 py-2 text-[11px] text-fg-subtle">
            The complete package, in one file.
          </p>
        </div>
      ) : null}
    </div>
  );
}

function NotGenerated() {
  return (
    <EmptyState
      title="Not generated"
      description="This section has not been produced yet. Use Regenerate to build it."
    />
  );
}

// --- copy helpers -----------------------------------------------------------

function researchText(workspace: Workspace): string {
  const research = workspace.research!;
  const lines = [
    `# ${research.headline}`,
    "",
    research.summary,
    "",
    `## Why it matters`,
    research.importance,
    "",
    `## Key facts`,
    ...research.key_facts.map((fact) => `- ${fact}`),
  ];
  if (research.timeline.length) {
    lines.push("", "## Timeline", ...research.timeline.map((e) => `- ${e.when}: ${e.what}`));
  }
  if (research.important_numbers.length) {
    lines.push(
      "",
      "## Numbers",
      ...research.important_numbers.map((n) => `- ${n.label}: ${n.value} (${n.context})`),
    );
  }
  lines.push("", "## Viewer questions", ...research.viewer_questions.map((q) => `- ${q}`));
  if (research.sources.length) {
    lines.push(
      "",
      "## Sources",
      ...research.sources.map((s) => `- ${s.title}${s.url ? ` (${s.url})` : ""}`),
    );
  }
  return lines.join("\n");
}

function seoText(workspace: Workspace): string {
  const seo = workspace.seo!;
  return [
    `Title: ${seo.title}`,
    "",
    seo.description,
    "",
    `Tags: ${seo.tags.join(", ")}`,
    `Hashtags: ${seo.hashtags.map((tag) => `#${tag}`).join(" ")}`,
    `Keywords: ${seo.keywords.map((keyword) => keyword.term).join(", ")}`,
  ].join("\n");
}

function uploadText(workspace: Workspace): string {
  const upload = workspace.upload_time!;
  return [
    `Recommended: ${upload.recommended_time}`,
    `Window: ${upload.window_start} to ${upload.window_end}`,
    `Confidence: ${upload.confidence.toFixed(0)}%`,
    "",
    ...upload.reasons.map((reason) => `- ${reason}`),
    "",
    upload.basis,
  ].join("\n");
}

/** The whole package as one Markdown document. */
function buildFullPackage(workspace: Workspace): string {
  const parts = [`# ${workspace.headline}`, ""];

  if (workspace.opportunity) {
    const o = workspace.opportunity;
    parts.push(
      "## Analysis",
      `Opportunity ${o.opportunity_score.toFixed(0)}/100 · urgency ${o.urgency.toFixed(0)} · confidence ${o.confidence.toFixed(0)}`,
      `Competition: ${o.competition_verdict}`,
      `Predicted views: ${o.predicted_views.low}–${o.predicted_views.expected}–${o.predicted_views.high}`,
      `Predicted CTR: ${percent(o.predicted_ctr.expected)}`,
      `Upload window: ${o.upload_window.label}`,
      "",
    );
  }
  if (workspace.research) parts.push(researchText(workspace), "");
  if (workspace.script) parts.push("## Script", fullScript(workspace.script), "");
  if (workspace.thumbnail) {
    parts.push(
      "## Thumbnail",
      `Text: ${workspace.thumbnail.text}`,
      `Emotion: ${workspace.thumbnail.emotion}`,
      `Colors: ${workspace.thumbnail.colors.join(", ")}`,
      "",
      "Image prompt:",
      workspace.thumbnail.image_prompt,
      "",
    );
  }
  if (workspace.seo) parts.push("## SEO", seoText(workspace), "");
  if (workspace.upload_time) parts.push("## Upload", uploadText(workspace));

  return parts.join("\n");
}

export { cx };
