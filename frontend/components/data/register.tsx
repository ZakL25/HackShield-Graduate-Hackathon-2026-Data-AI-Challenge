"use client";
import { useApi } from "@/lib/queries";
import { type Model, euro } from "@/lib/api";
import { ClaimTable, Empty, Pending, RequestError } from "./shared";
export function BureauRegister() {
  const query = useApi<Model<"DashboardSummary">>("/api/dashboard/summary", 15_000);
  return <>
    {query.isPending && <Pending/>}<RequestError error={query.error} retry={() => void query.refetch()}/>
    {query.data && <><div className="register-summary"><span>{query.data.processed} dossier(s) analysé(s)</span><span>Revue : {query.data.review_rate == null ? "Non mesurée" : Math.round(query.data.review_rate * 100) + " %"}</span><span>Latence moyenne : {query.data.mean_latency_ms == null ? "Non mesurée" : query.data.mean_latency_ms.toFixed(0) + " ms"}</span><span>Coût moyen : {query.data.mean_cost_eur == null ? "Non mesuré" : euro(query.data.mean_cost_eur)}</span></div>{query.data.recent.length ? <ClaimTable items={query.data.recent}/> : <Empty>Aucun dossier importé. Ouvrez le registre pour charger une entrée synthétique ou vos pièces locales.</Empty>}</>}
  </>;
}
