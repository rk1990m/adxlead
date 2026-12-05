import type { Metadata } from "next";
import { SectionsPage } from "@/components/site/simple";

export const metadata: Metadata = { title: "Acceptable use policy", description: "AdxLead is for honest, one-to-one business outreach. What you may send, what we watch, and what happens when the rules are broken.", alternates: { canonical: "/acceptable-use" } };

export default function AcceptableUse() {
  return (
    <SectionsPage cta={false}
      title="Acceptable use policy"
      intro={<p>AdxLead is for honest, one-to-one business outreach. These rules protect the people you write to and every customer&apos;s email delivery. Last updated December 2026.</p>}
      sections={[
        ["Allowed", <ul key="1"><li>Writing to businesses about a service relevant to them</li><li>Following up a few times, and stopping when they say no</li><li>Newsletters to people who agreed, through your own Mailchimp or Brevo</li></ul>],
        ["Not allowed", <ul key="2"><li>Bought, rented or scraped lists of personal (non-business) addresses</li><li>Misleading subjects, fake replies (&quot;Re:&quot; on a first email) or pretending to be someone else</li><li>Scams, adult content, gambling, weapons, unlicensed financial or medical offers, or anything illegal where you or the recipient are</li><li>Removing the unsubscribe link or postal address, or emailing people who opted out</li><li>Using AdxLead to send bulk marketing from cold mailboxes</li></ul>],
        ["What we watch", <p key="3">Bounce rates, unsubscribes, spam complaints and the content of emails. Mailboxes pause on their own when bounces are high.</p>],
        ["If rules are broken", <p key="4">We may pause sending, ask you to change a campaign, or close the account without a refund for serious or repeated abuse.</p>],
        ["Report abuse", <p key="5">Received an email sent through AdxLead that breaks these rules? Use the unsubscribe link in it, and tell us through the contact page.</p>],
      ]}
    />
  );
}
