"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState, useTransition } from "react";
import { Badge, Button, StatusDot, cx } from "@/components/ui";
import { apiRequest } from "@/lib/api/client";

interface SystemStatus {
  app_env: string;
  database: { ok: boolean };
  ai: { provider: string; api_key_configured: boolean };
}

interface HealthResponse {
  status: string;
  version: string;
}

interface SystemConfig {
  news_provider: string;
}

/**
 * Persistent status strip.
 *
 * Reports what the backend is actually configured with rather than what the
 * frontend assumes, and says plainly when it cannot reach it at all.
 */
export function TopBar() {
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [newsProvider, setNewsProvider] = useState<string | null>(null);
  const [reachable, setReachable] = useState<boolean | null>(null);

  const load = useCallback(async () => {
    try {
      const [systemStatus, healthResponse, config] = await Promise.all([
        apiRequest<SystemStatus>("/system/status"),
        apiRequest<HealthResponse>("/health"),
        apiRequest<SystemConfig>("/system/config"),
      ]);
      setStatus(systemStatus);
      setHealth(healthResponse);
      setNewsProvider(config.news_provider);
      setReachable(true);
    } catch {
      setReachable(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const refresh = () => {
    void load();
    // Also re-run the server components on the current route.
    startTransition(() => router.refresh());
  };

  const healthy = reachable === null ? null : reachable && (status?.database.ok ?? false);

  return (
    <header className="glass sticky top-0 z-20 flex h-14 items-center justify-between gap-4 border-b border-border px-6">
      <div className="flex items-center gap-2 text-xs text-fg-muted">
        <StatusDot
          ok={healthy}
          title={
            healthy === null
              ? "Checking the backend"
              : healthy
                ? "Backend and database healthy"
                : "Backend unreachable"
          }
        />
        <span className={cx(healthy === false && "text-danger")}>
          {reachable === false
            ? "Backend unreachable"
            : healthy === null
              ? "Checking…"
              : "System healthy"}
        </span>
      </div>

      <div className="flex items-center gap-2">
        {status ? (
          <Badge variant={status.ai.api_key_configured ? "accent" : "warning"}>
            AI: {status.ai.provider}
            {status.ai.api_key_configured ? "" : " (no key)"}
          </Badge>
        ) : null}
        {newsProvider ? <Badge>News: {newsProvider}</Badge> : null}
        {status ? <Badge>{status.app_env}</Badge> : null}
        {health ? (
          <span className="tabular text-[11px] text-fg-subtle">v{health.version}</span>
        ) : null}
        <Button size="sm" onClick={refresh} loading={pending}>
          Refresh
        </Button>
      </div>
    </header>
  );
}
