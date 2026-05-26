import type { Metadata } from "next";
import Link from "next/link";
import { Geist, Geist_Mono } from "next/font/google";
import { Toaster } from "sonner";
import "./globals.css";

const geistSans = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });
const geistMono = Geist_Mono({ variable: "--font-geist-mono", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "BrandVoice — agentic content engine",
  description:
    "Multi-channel content engine with a hard 'doesn't sound AI-generated' bar, multi-provider routing, audit trail, and regression evals.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}>
      <body className="min-h-full flex flex-col">
        <header className="border-b border-border bg-background/60 backdrop-blur sticky top-0 z-30">
          <div className="mx-auto flex w-full max-w-6xl items-center justify-between px-6 py-4">
            <Link href="/" className="flex items-center gap-2">
              <div className="size-7 rounded-md bg-foreground text-background grid place-items-center font-bold text-sm">
                BV
              </div>
              <div className="font-semibold tracking-tight">BrandVoice</div>
              <span className="text-xs text-muted-foreground hidden sm:inline">
                · agentic content engine
              </span>
            </Link>
            <nav className="flex items-center gap-4 text-sm">
              <Link
                href="/"
                className="text-muted-foreground hover:text-foreground transition-colors"
              >
                Home
              </Link>
              <Link
                href="/evals"
                className="text-muted-foreground hover:text-foreground transition-colors"
              >
                Evals
              </Link>
              <a
                href="https://github.com/"
                className="text-muted-foreground hover:text-foreground transition-colors"
                target="_blank"
                rel="noopener noreferrer"
              >
                GitHub
              </a>
            </nav>
          </div>
        </header>

        <main className="flex-1 w-full mx-auto max-w-6xl px-6 py-8">{children}</main>

        <footer className="border-t border-border py-4 text-center text-xs text-muted-foreground">
          BrandVoice · multi-provider · audited · evaluated
        </footer>

        <Toaster richColors position="bottom-right" />
      </body>
    </html>
  );
}
