import type { Metadata } from "next";
import { SectionsPage } from "@/components/site/simple";
import { CookieSettingsLink } from "@/components/site/consent";
import { updatedLine } from "@/components/site/legal";

export const metadata: Metadata = {
  title: "Cookie policy",
  description: "Which cookies the AdxLead website and app use: Google tags on the public site only with your consent in the UK and EU, one sign-in cookie in the app.",
  alternates: { canonical: "/cookies" },
};

export default function Cookies() {
  return (
    <SectionsPage cta={false}
      title="Cookie policy"
      intro={<p>What this website and the app store in your browser, and how to choose. {updatedLine}</p>}
      sections={[
        ["This website", <><p>We use Google Tag Manager, which loads Google Analytics and ad measurement tags to count visits and see which pages and ads help. These set cookies from Google (such as <code>_ga</code>).</p>
          <p>In the UK, the EU, the EEA and Switzerland they load only after you press &quot;Accept analytics&quot;. Elsewhere they load by default and you can turn them off at any time.</p></>],
        ["Change your choice", <p>Use <CookieSettingsLink className="text-lav-ink underline underline-offset-4" /> (also in the footer of every page). Rejecting stops the tags from loading on your next page view; you can also delete cookies in your browser settings.</p>],
        ["The app", <p>The app uses one essential sign-in cookie to keep you logged in and protect your forms. It has no analytics or advertising cookies, and Google tags never run inside it, on report or proposal pages, or on unsubscribe pages.</p>],
        ["Saved in your browser", <p>Small choices, such as the currency on the pricing page and your cookie choice, are saved in your browser&apos;s local storage only and never sent to us.</p>],
        ["Do not sell or share", <p>We don&apos;t sell personal data. If you are in California or another US state that gives you the right to opt out of &quot;sharing&quot; for advertising, rejecting cookies above does that for this website.</p>],
      ]}
    />
  );
}
