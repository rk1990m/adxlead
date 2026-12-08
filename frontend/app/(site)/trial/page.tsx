import { pageMeta } from "@/components/site/meta";
import { SectionsPage } from "@/components/site/simple";
import { updatedLine } from "@/components/site/legal";

export const metadata = pageMeta({
  title: "Free trial policy",
  description: "One free 14-day trial per business, no card needed: what the trial includes, its limits, what happens when it ends, and why extra trial accounts are closed.",
  path: "/trial",
});

export default function Trial() {
  return (
    <SectionsPage cta={false}
      title="Free trial policy"
      intro={<p>The free trial lets you see AdxLead work on your own buyers before you pay. It is part of the <a href="/terms">terms of service</a>. {updatedLine}</p>}
      sections={[
        ["Length and cost", <p>14 days from the day you confirm your business email. No card is needed and nothing is charged automatically when it ends.</p>],
        ["One per business", <p>One trial per person, business, email domain and payment method. Accounts created to get another trial are closed without notice, and the business may be refused future accounts.</p>],
        ["What it includes", <ul>
          <li>Up to 100 leads, taken from businesses AdxLead has already found and checked</li>
          <li>Up to 100 cold emails in total, however many leads you add yourself. Replies to people who answer are not counted</li>
          <li>Your first 30 cold emails written by AI and sent automatically; after that, emails use templates and wait for your approval</li>
          <li>Replies sorted for you to answer (no AI replies), one AI-drafted campaign playbook and up to two proposals</li>
          <li>No bulk email connection (Mailchimp or Brevo) during the trial</li>
        </ul>],
        ["When it starts", <p>Your trial starts as soon as you confirm your business email. We may review an account and hold it before it sends, and we will email you if we do.</p>],
        ["When it ends", <p>Your account stays open but stops finding leads and sending new emails. Replies to emails you already sent still arrive. Choose a plan to continue; your campaigns and leads are kept for 30 days, then deleted if you don&apos;t.</p>],
        ["The same rules apply", <p>The <a href="/acceptable-use">acceptable use policy</a> applies in full during the trial. A trial used for spam or misuse is closed at once.</p>],
      ]}
    />
  );
}
