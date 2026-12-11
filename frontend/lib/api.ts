// Transport uniquement : aucun contrat métier n’est inventé avant le snapshot de A.
export class ApiError extends Error {
  constructor(public readonly status: number, public readonly code: string, message: string, public readonly details: unknown = null) { super(message); this.name = "ApiError"; }
}
export async function requestApi(path: string, options: RequestInit = {}): Promise<unknown> {
  const base = process.env.NEXT_PUBLIC_API_BASE_URL;
  if (!base) throw new ApiError(0, "API_NOT_CONFIGURED", "L’URL du backend n’est pas configurée.");
  if (!path.startsWith("/") || path.startsWith("//") || path.includes("\\") || /[\r\n]/.test(path)) throw new ApiError(0, "INVALID_API_PATH", "Chemin API invalide.");
  if (process.env.NEXT_PUBLIC_USE_FIXTURES === "true") throw new ApiError(0, "FIXTURES_UNAVAILABLE", "Les fixtures nécessitent le contrat OpenAPI partagé.");
  const headers = new Headers(options.headers);
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  let response: Response;
  try { response = await fetch(base.replace(/\/$/, "") + path, { ...options, headers, signal: options.signal ?? AbortSignal.timeout(15_000) }); }
  catch (error) { if (options.signal?.aborted) throw error; throw new ApiError(0, "NETWORK_ERROR", "Backend inaccessible ou délai dépassé."); }
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const error = payload && typeof payload === "object" && "error" in payload ? payload.error : null;
    const record = error && typeof error === "object" ? error as Record<string, unknown> : {};
    throw new ApiError(response.status, typeof record.code === "string" ? record.code : "HTTP_ERROR", typeof record.message === "string" ? record.message : "La requête a échoué.", record.details);
  }
  if (response.status !== 204 && payload === null) throw new ApiError(response.status, "INVALID_RESPONSE", "Réponse JSON attendue.");
  return payload;
}

