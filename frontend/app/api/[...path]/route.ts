import { NextRequest } from "next/server";
export const runtime = "nodejs";
async function proxy(request: NextRequest, context: { params: Promise<{ path: string[] }> }) {
  const { path } = await context.params;
  if (!path.length || path.some(part => !/^[a-zA-Z0-9_-]+$/.test(part))) return Response.json({ error: { code: "invalid_path", message: "Chemin API invalide." } }, { status: 400 });
  const backend = (process.env.CLAIMLENS_BACKEND_URL || "http://127.0.0.1:8000").replace(/\/$/, "");
  const headers = new Headers();
  for (const name of ["content-type", "last-event-id"]) { const value = request.headers.get(name); if (value) headers.set(name, value); }
  const streaming = path[path.length - 1] === "events";
  try {
    const response = await fetch(backend + "/api/" + path.map(encodeURIComponent).join("/") + request.nextUrl.search, {
      method: request.method, headers, body: request.method === "POST" ? await request.arrayBuffer() : undefined,
      signal: streaming ? request.signal : AbortSignal.any([request.signal, AbortSignal.timeout(30_000)]), cache: "no-store",
    });
    const outgoing = new Headers({ "Cache-Control": "no-store" });
    for (const name of ["content-type", "content-disposition", "x-accel-buffering"]) { const value = response.headers.get(name); if (value) outgoing.set(name, value); }
    return new Response(response.body, { status: response.status, headers: outgoing });
  } catch {
    return Response.json({ error: { code: "backend_unavailable", message: "Backend inaccessible ou délai dépassé.", details: {} } }, { status: 502 });
  }
}
export { proxy as GET, proxy as POST };
