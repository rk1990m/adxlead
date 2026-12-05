import type { Metadata } from "next";
import { SectionsPage } from "@/components/site/simple";

export const metadata: Metadata = { title: "Cookie policy", description: "Which cookies the AdxLead website and app use: Google tags on the public site only, one sign-in cookie in the app, and how to block them.", alternates: { canonical: "/cookies" } };

export default function Cookies() {
  return (
    <SectionsPage cta={false}
      title="Cookie policy"
      intro={<p>What this website and the app store in your browser. Last updated December 2026.</p>}
      sections={[
        ["This website", <p key="1">We use Google Tag Manager, which may load Google Analytics and advertising tags to count visits and measure our ads. These set cookies from Google. They run only on these public pages.</p>],
        ["The app", <p key="2">The app uses one sign-in cookie to keep you logged in and protect your forms. It has no analytics or advertising cookies.</p>],
        ["Your choice", <p key="3">You can block or delete cookies in your browser settings. The website works without them; the app needs its sign-in cookie.</p>],
        ["Your settings", <p key="4">Small choices such as the currency on the pricing page are saved in your browser only.</p>],
      ]}
    />
  );
}
