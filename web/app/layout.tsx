import type { Metadata } from "next";
import Link from "next/link";
import type { ReactNode } from "react";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "AI News Digest", template: "%s | AI News Digest" },
  description: "A daily email with AI news selected around the topics you choose.",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-dvh">
        <header className="site-header">
          <nav className="shell flex min-h-16 flex-wrap items-center justify-between gap-x-6 gap-y-2 py-3" aria-label="Main">
            <Link className="wordmark" href="/">AI News Digest</Link>
            <Link href="/manage" className="text-link">Manage subscription</Link>
          </nav>
        </header>
        {children}
      </body>
    </html>
  );
}
