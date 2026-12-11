"use client";
import { useApi } from "@/lib/queries";
import type { Model } from "@/lib/api";
export function HealthIndicator() {
  const query = useApi<Model<"Health">>("/api/health", 30_000);
  return <span className="connection-status" role="status"><span className={"connection-dot" + (query.data ? " connected" : "")}/>{query.data ? "API " + query.data.api_version + " · connectée" : query.isPending ? "Connexion à l’API…" : "API inaccessible"}</span>;
}
