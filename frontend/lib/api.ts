import type { components } from "./api-types";

export type Model<K extends keyof components["schemas"]> = components["schemas"][K];
export const apiBase = (process.env.NEXT_PUBLIC_API_BASE_URL || "").replace(/\/$/, "");
export const claimPath = (id: string) => "/api/claims/" + encodeURIComponent(id);
export const versionPath = (id: string, section: string, version: number) => claimPath(id) + "/" + section + "?version=" + version;

export class ApiError extends Error {
  constructor(public readonly status: number, public readonly code: string, message: string, public readonly details: unknown = null) {
    super(message); this.name = "ApiError";
  }
}
export async function requestApi<T>(path: string, options: RequestInit = {}): Promise<T> {
  if (!path.startsWith("/api/") || path.includes("\\") || /[\r\n]/.test(path)) throw new ApiError(0, "INVALID_API_PATH", "Chemin API invalide.");
  if (process.env.NEXT_PUBLIC_USE_FIXTURES === "true") throw new ApiError(0, "FIXTURES_UNAVAILABLE", "Désactivez les fixtures pour accéder à l’API réelle.");
  const headers = new Headers(options.headers);
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  let response: Response;
  try { response = await fetch((path.startsWith("/api/research") ? "" : apiBase) + path, { ...options, headers, cache: "no-store", signal: options.signal ?? AbortSignal.timeout(30_000) }); }
  catch (error) {
    if (options.signal?.aborted) throw error;
    throw new ApiError(0, "NETWORK_ERROR", "Backend inaccessible ou délai dépassé. Vérifiez le serveur et l’origine CORS.");
  }
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const envelope = payload && typeof payload === "object" && "error" in payload ? payload.error : null;
    const record = envelope && typeof envelope === "object" ? envelope as Record<string, unknown> : {};
    throw new ApiError(response.status, typeof record.code === "string" ? record.code : "HTTP_ERROR", typeof record.message === "string" ? record.message : "La requête a échoué.", record.details);
  }
  if (response.status !== 204 && payload === null) throw new ApiError(response.status, "INVALID_RESPONSE", "Réponse JSON attendue.");
  return payload as T;
}
export function postApi<T>(path: string, data?: unknown): Promise<T> {
  return requestApi<T>(path, { method: "POST", body: data instanceof FormData ? data : JSON.stringify(data ?? {}) });
}
export async function downloadExport(id: string) {
  const result = await requestApi<Model<"Export">>(claimPath(id) + "/export");
  saveFile(JSON.stringify(result, null, 2), "application/json", id + ".json");
}
export function saveFile(content: string, mime: string, filename: string) {
  const url = URL.createObjectURL(new Blob([content], { type: mime }));
  const link = document.createElement("a"); link.href = url; link.download = filename; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export const euro = (value: number | null | undefined) => value == null ? "Non déterminé" : new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR" }).format(value);
export const dateLabel = (value: string) => new Date(value).toLocaleString("fr-FR");
