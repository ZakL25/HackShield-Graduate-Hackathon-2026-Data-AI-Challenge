"use client";
import { useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ThemeProvider } from "next-themes";
export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 15_000, refetchOnWindowFocus: false } } }));
  return <ThemeProvider attribute="data-theme" defaultTheme="light" enableSystem={false}><QueryClientProvider client={client}>{children}</QueryClientProvider></ThemeProvider>;
}

