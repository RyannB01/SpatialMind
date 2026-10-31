import { NextResponse } from "next/server";
import { headers } from "next/headers";

const configuredBackend = process.env.SPATIALMIND_API_URL ?? "http://127.0.0.1:8000";
export const backend = configuredBackend.replace(/\/+$/, "");

const unavailableDetail = "SpatialMind's local PC service is unavailable. Start the local services on the processing PC, then retry.";

export async function fetchBackend(path: string, init?: RequestInit): Promise<Response | null> {
  try {
    const inbound = await headers();
    const outgoing = new Headers(init?.headers);
    if (inbound.get("cookie")) outgoing.set("cookie", inbound.get("cookie")!);
    if (inbound.get("authorization")) outgoing.set("authorization", inbound.get("authorization")!);
    return await fetch(`${backend}${path}`, { cache: "no-store", ...init, headers: outgoing });
  } catch {
    return null;
  }
}

export function backendUnavailableResponse() {
  return NextResponse.json(
    { detail: unavailableDetail },
    { status: 503, headers: { "Cache-Control": "no-store" } },
  );
}

export async function jsonProxyResponse(response: Response | null) {
  if (!response) return backendUnavailableResponse();

  try {
    return NextResponse.json(await response.json(), {
      status: response.status,
      headers: { "Cache-Control": "no-store" },
    });
  } catch {
    return NextResponse.json(
      { detail: response.ok ? "The local service returned an unreadable response." : "The local service could not complete this request." },
      { status: response.ok ? 502 : response.status, headers: { "Cache-Control": "no-store" } },
    );
  }
}

export function binaryProxyResponse(response: Response | null, fallbackContentType: string, contentDisposition?: string) {
  if (!response) {
    return new Response(unavailableDetail, {
      status: 503,
      headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" },
    });
  }

  const headers = new Headers({
    "Content-Type": response.headers.get("content-type") ?? fallbackContentType,
    "Cache-Control": "no-store",
  });
  if (contentDisposition) headers.set("Content-Disposition", contentDisposition);
  return new Response(response.body, { status: response.status, headers });
}
