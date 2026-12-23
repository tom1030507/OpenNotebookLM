import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import { headers } from "next/headers";
import NotificationProvider from "@/components/NotificationProvider";
import DialogHost from "@/components/DialogHost";
import { initializeTheme } from "@/lib/theme";
import "./globals.css";
import 'katex/dist/katex.min.css';

const themeInitializationScript = `(${initializeTheme.toString()})();`;

// next/font downloads the files at build time and serves them from this app,
// so a self-hosted instance never calls out to Google Fonts at runtime.
const geist = Geist({ subsets: ["latin"], variable: "--font-geist", display: "swap" });
const geistMono = Geist_Mono({ subsets: ["latin"], variable: "--font-geist-mono", display: "swap" });

export const metadata: Metadata = {
  title: "OpenNotebookLM — Your research workspace",
  description: "Read your sources, ask questions with citations, and keep your research in one workspace.",
};

export default async function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  // Set by proxy.ts for this one response. Reading it also keeps every page from
  // being prerendered, where Next.js could not put a nonce on its scripts.
  const nonce = (await headers()).get('x-nonce') ?? undefined;

  return (
    <html lang="en" className={`${geist.variable} ${geistMono.variable}`} suppressHydrationWarning>
      <head>
        {/* Browsers hide a nonce from the page, so it never matches on hydration. */}
        <script nonce={nonce} suppressHydrationWarning dangerouslySetInnerHTML={{ __html: themeInitializationScript }} />
      </head>
      <body className="antialiased">
        <NotificationProvider />
        <DialogHost />
        {children}
      </body>
    </html>
  );
}
