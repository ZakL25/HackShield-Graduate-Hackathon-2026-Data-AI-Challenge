"use client";
import { useQuery } from "@tanstack/react-query";
import { requestApi } from "./api";
export function useApi<T>(path: string | null, interval: number | false = false) {
  return useQuery<T, Error>({ queryKey: ["api", path], queryFn: ({ signal }) => requestApi<T>(path!, { signal }), enabled: path !== null, refetchInterval: interval });
}
