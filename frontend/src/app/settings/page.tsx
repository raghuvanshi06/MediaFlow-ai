import {
  Badge,
  Card,
  ErrorState,
  PageHeader,
  SectionHeading,
  StatusDot,
} from "@/components/ui";
import { apiRequest } from "@/lib/api/client";
import { safeServerFetch } from "@/lib/api/server";

export const dynamic = "force-dynamic";

interface SystemStatus {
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
  content: { news_items: number; packages: number; last_ingest_at: string | null };
}

interface HealthResponse {
  status: string;
  version: string;
}

/**
 * Read-only system panel.
 *
 * Reports what the backend is configured with. Secrets are reported only as
 * present or absent — the backend redacts them and this page never asks for
 * more than that.
 */
export default async function SettingsPage() {
  const result = await safeServerFetch(async (options) => {
    const [status, health, config] = await Promise.all([
      apiRequest<SystemStatus>("/system/status", options),
      apiRequest<HealthResponse>("/health", options),
      apiRequest<Record<string, unknown>>("/system/config", options),
    ]);
    return { status, health, config };
  });

  if (result.error !== null) {
    return (
      <>
        <PageHeader title="Settings" />
        <ErrorState title="The backend is not reachable" message={result.error} />
      </>
    );
  }

  const { status, health, config } = result.data;

  return (
    <div className="max-w-4xl">
      <PageHeader
        title="Settings"
        subtitle="Read-only. Configuration lives in the backend .env and is never editable from the browser."
      />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <SectionHeading title="AI provider" />
          <dl className="space-y-2.5 text-sm">
            <Row label="Provider">
              <span className="capitalize">{status.ai.provider}</span>
            </Row>
            <Row label="API key">
              {status.ai.api_key_configured ? (
                <Badge variant="success">configured</Badge>
              ) : (
                <Badge variant="warning">not configured</Badge>
              )}
            </Row>
            <Row label="Grounding">
              <Badge variant={status.ai.grounding_enabled ? "accent" : "neutral"}>
                {status.ai.grounding_enabled ? "enabled" : "disabled"}
              </Badge>
            </Row>
            <Row label="Runs (24h)">
              <span className="tabular">
                {status.ai.runs_24h}
                {status.ai.failures_24h > 0 ? (
                  <span className="text-danger"> · {status.ai.failures_24h} failed</span>
                ) : null}
              </span>
            </Row>
          </dl>

          <p className="mb-2 mt-4 text-[11px] uppercase tracking-wider text-fg-subtle">
            Model roles
          </p>
          <ul className="space-y-1">
            {Object.entries(status.ai.models).map(([role, model]) => (
              <li key={role} className="flex items-center justify-between gap-2 text-sm">
                <span className="capitalize text-fg-muted">{role}</span>
                <code className="rounded bg-surface-2 px-1.5 py-0.5 font-mono text-xs">
                  {model}
                </code>
              </li>
            ))}
          </ul>
          <p className="mt-3 text-[11px] text-fg-subtle">
            Agents request a role, never a model name. Changing a model is an
            environment change.
          </p>
        </Card>

        <Card>
          <SectionHeading title="News provider" />
          <dl className="space-y-2.5 text-sm">
            <Row label="Provider">
              <span className="capitalize">{String(config.news_provider ?? "—")}</span>
            </Row>
            <Row label="API key">
              {config.news_api_key ? (
                <Badge variant="success">configured</Badge>
              ) : (
                <Badge variant="warning">not configured</Badge>
              )}
            </Row>
            <Row label="Default country">
              <span className="uppercase">{String(config.news_default_country ?? "—")}</span>
            </Row>
            <Row label="Default language">
              <span className="uppercase">
                {String(config.news_default_language ?? "—")}
              </span>
            </Row>
            <Row label="Page cap">
              <span className="tabular">
                {String(config.news_max_items_per_source ?? "—")}
              </span>
            </Row>
            <Row label="Last ingest">
              <span className="text-fg-muted">
                {status.content.last_ingest_at
                  ? new Date(status.content.last_ingest_at).toLocaleString("en")
                  : "never"}
              </span>
            </Row>
          </dl>
        </Card>

        <Card>
          <SectionHeading title="Database and jobs" />
          <dl className="space-y-2.5 text-sm">
            <Row label="Database">
              <span className="inline-flex items-center gap-2">
                <StatusDot ok={status.database.ok} />
                <code className="font-mono text-xs">{status.database.url_scheme}</code>
              </span>
            </Row>
            <Row label="News items">
              <span className="tabular">{status.content.news_items}</span>
            </Row>
            <Row label="Packages">
              <span className="tabular">{status.content.packages}</span>
            </Row>
            <Row label="Jobs queued">
              <span className="tabular">{status.jobs.queued}</span>
            </Row>
            <Row label="Jobs running">
              <span className="tabular">{status.jobs.running}</span>
            </Row>
            <Row label="Jobs failed (24h)">
              <span className={status.jobs.failed_24h > 0 ? "text-danger" : ""}>
                {status.jobs.failed_24h}
              </span>
            </Row>
          </dl>
        </Card>

        <Card>
          <SectionHeading title="Application" />
          <dl className="space-y-2.5 text-sm">
            <Row label="Version">
              <span className="tabular">v{health.version}</span>
            </Row>
            <Row label="Environment">
              <Badge>{status.app_env}</Badge>
            </Row>
            <Row label="Timezone">
              <span>{status.timezone}</span>
            </Row>
            <Row label="Scoring profile">
              <code className="rounded bg-surface-2 px-1.5 py-0.5 font-mono text-xs">
                {String(config.active_scoring_profile ?? "—")}
              </code>
            </Row>
            <Row label="Worker mode">
              <span>{String(config.worker_mode ?? "—")}</span>
            </Row>
            <Row label="Checked">
              <span className="text-fg-muted">
                {new Date(status.checked_at).toLocaleTimeString("en")}
              </span>
            </Row>
          </dl>
          <p className="mt-4 text-[11px] leading-relaxed text-fg-subtle">
            Private single-user workspace. No authentication, no accounts, no billing.
            The backend binds 127.0.0.1 and the browser reaches it only through this
            application.
          </p>
        </Card>
      </div>

      <Card className="mt-4">
        <SectionHeading
          title="Channel baselines"
          hint="Every predicted band is anchored to these. Set them in the backend .env."
        />
        <div className="grid gap-3 sm:grid-cols-3">
          <Baseline
            label="Baseline views"
            value={String(config.channel_baseline_views ?? "—")}
          />
          <Baseline
            label="Baseline CTR"
            value={
              typeof config.channel_baseline_ctr === "number"
                ? `${(config.channel_baseline_ctr * 100).toFixed(1)}%`
                : "—"
            }
          />
          <Baseline
            label="Baseline watch time"
            value={`${String(config.channel_baseline_avd_sec ?? "—")}s`}
          />
        </div>
      </Card>
    </div>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex items-center justify-between gap-3">
      <dt className="text-fg-muted">{label}</dt>
      <dd className="text-right">{children}</dd>
    </div>
  );
}

function Baseline({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-border bg-surface-2 p-3">
      <p className="text-[11px] uppercase tracking-wider text-fg-subtle">{label}</p>
      <p className="tabular mt-1 text-lg font-semibold">{value}</p>
    </div>
  );
}
