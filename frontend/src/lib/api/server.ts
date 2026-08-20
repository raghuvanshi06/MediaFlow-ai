import "server-only";

/**
 * Server-side backend configuration.
 *
 * Imported only by the BFF proxy and Server Components. `server-only` makes
 * accidentally importing this into a Client Component a build error, which is
 * what keeps BACKEND_URL and INTERNAL_API_SECRET off the browser.
 */

export interface BackendConfig {
  url: string;
  internalSecret: string;
}

export function getBackendConfig(): BackendConfig {
  const url = process.env.BACKEND_URL;
  if (!url) {
    // Fail clearly rather than silently defaulting to a guessed address.
    throw new Error(
      "BACKEND_URL is not set. Copy frontend/.env.example to frontend/.env.local.",
    );
  }
  return {
    url: url.replace(/\/$/, ""),
    internalSecret: process.env.INTERNAL_API_SECRET ?? "",
  };
}

/**
 * Fetch options for a Server Component.
 *
 * Server Components have no origin to resolve a relative URL against, so they
 * call the backend directly rather than looping through the BFF proxy. The
 * internal secret travels with the request and never leaves the server.
 */
export function serverOptions(): { baseUrl: string; headers: Record<string, string> } {
  const backend = getBackendConfig();
  return {
    baseUrl: backend.url,
    headers: backend.internalSecret
      ? { "x-internal-secret": backend.internalSecret }
      : {},
  };
}

/**
 * Run a server-side fetch, returning null instead of throwing.
 *
 * A page that cannot reach the backend should render its own error state, not
 * a Next.js crash screen.
 */
export async function safeServerFetch<T>(
  load: (options: ReturnType<typeof serverOptions>) => Promise<T>,
): Promise<{ data: T; error: null } | { data: null; error: string }> {
  try {
    return { data: await load(serverOptions()), error: null };
  } catch (error) {
    return {
      data: null,
      error:
        error instanceof Error
          ? error.message
          : "The MediaFlow backend is not reachable.",
    };
  }
}
