import { NextRequest, NextResponse } from "next/server";
import { getBackendConfig } from "@/lib/api/server";
import type { ApiErrorBody } from "@/lib/api/types";

/**
 * BFF proxy.
 *
 * The browser only ever talks to this same-origin route. The backend address
 * and the internal secret are read here, on the server, so neither reaches
 * the client. This is the security boundary described in docs/architecture.md.
 */

export const dynamic = "force-dynamic";

const HOP_BY_HOP = new Set([
  "connection",
  "keep-alive",
  "transfer-encoding",
  "upgrade",
  "host",
  "content-length",
]);

function proxyError(message: string, correlationId: string): NextResponse {
  // The frontend must always receive the documented envelope, even when the
  // backend never answered.
  const body: ApiErrorBody = {
    error: {
      code: "AI_UNAVAILABLE",
      message,
      retryable: true,
      correlation_id: correlationId,
      details: null,
    },
  };
  return NextResponse.json(body, { status: 502 });
}

async function proxy(request: NextRequest): Promise<Response> {
  const correlationId =
    request.headers.get("x-request-id") ?? crypto.randomUUID();

  let backend;
  try {
    backend = getBackendConfig();
  } catch (error) {
    return proxyError(
      error instanceof Error ? error.message : "Backend is not configured.",
      correlationId,
    );
  }

  const incoming = new URL(request.url);
  const target = `${backend.url}${incoming.pathname}${incoming.search}`;

  const headers = new Headers();
  request.headers.forEach((value, key) => {
    if (!HOP_BY_HOP.has(key.toLowerCase())) headers.set(key, value);
  });
  headers.set("x-request-id", correlationId);
  if (backend.internalSecret) {
    headers.set("x-internal-secret", backend.internalSecret);
  }

  const hasBody = request.method !== "GET" && request.method !== "HEAD";

  try {
    const response = await fetch(target, {
      method: request.method,
      headers,
      body: hasBody ? await request.arrayBuffer() : undefined,
      cache: "no-store",
      redirect: "manual",
    });

    const responseHeaders = new Headers();
    response.headers.forEach((value, key) => {
      if (!HOP_BY_HOP.has(key.toLowerCase())) responseHeaders.set(key, value);
    });
    responseHeaders.set("x-request-id", correlationId);

    return new NextResponse(response.body, {
      status: response.status,
      statusText: response.statusText,
      headers: responseHeaders,
    });
  } catch {
    return proxyError(
      "The MediaFlow backend is not reachable. Start it on the configured BACKEND_URL.",
      correlationId,
    );
  }
}

export const GET = proxy;
export const POST = proxy;
export const PUT = proxy;
export const PATCH = proxy;
export const DELETE = proxy;
