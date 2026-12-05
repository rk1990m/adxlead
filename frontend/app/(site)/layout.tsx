import type { Metadata } from "next";
import { GoogleTagManager } from "@/components/landing/google-tag-manager";
import { SiteFooter, SiteHeader } from "@/components/site/chrome";

export const metadata: Metadata = {
  metadataBase: new URL("https://adxlead.com"),
  robots: { index: true, follow: true },
  openGraph: { siteName: "AdxLead", type: "website" },
};

/** The public website (adxlead.com). Google Tag Manager runs only on these pages, never in the app. */
export default function SiteLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="site min-h-dvh text-ink">
      <GoogleTagManager />
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-50 focus:rounded-md focus:bg-white focus:px-3 focus:py-2">Skip to content</a>
      <SiteHeader />
      <main id="main">{children}</main>
      <SiteFooter />
    </div>
  );
}
