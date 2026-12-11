import type { Metadata } from "next";
import { Providers } from "@/components/providers";
import { AppShell } from "@/components/layout/app-shell";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "ClaimLens — AXA HackShield", template: "%s | ClaimLens" },
  description: "Chaque décision montre ses preuves et ce qui manque pour avancer.",
};
export default function RootLayout({ children }: { children: React.ReactNode }) {
  return <html lang="fr" suppressHydrationWarning><body><Providers><AppShell>{children}</AppShell></Providers></body></html>;
}
