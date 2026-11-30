import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Fruition Console",
  description: "Voice orchestrator console: leads, test calls, calls and packs per client.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en-AU" className="h-full antialiased">
      <body className="min-h-full bg-bg text-ink">{children}</body>
    </html>
  );
}
