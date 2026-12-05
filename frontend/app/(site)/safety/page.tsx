import type { Metadata } from "next";
import { SectionsPage } from "@/components/site/simple";

export const metadata: Metadata = {
  title: { absolute: "Safety and control: how AdxLead keeps outreach clean" },
  description: "Approval mode, sensitive replies to you, checked emails, safe sending limits, unsubscribes that stick, and addresses that are found, never guessed.",
  alternates: { canonical: "/safety" },
};

export default function Safety() {
  return (
    <SectionsPage
      title="It works on its own. It doesn't act behind your back."
      intro={<p>Cold email only works if people trust it and mailbox providers do too. These rules are built in for every account, including ours.</p>}
      sections={[
        ["Approval first", <p key="1">New campaigns start in approval mode: every email waits for you to approve, edit or skip it. The first emails of every new campaign wait for you even on autopilot. One switch pauses everything.</p>],
        ["Checked before it goes", <><p>A second AI reads every email the first one writes. Emails with numbers or prices that aren&apos;t in your facts, links to other sites, email addresses or your banned phrases are held back.</p><p>If a draft is weak it is rewritten once; if it is still weak, a plain template is used or it waits for you.</p></>],
        ["Sensitive replies come to you", <p key="3">Contracts, NDAs, refunds, custom prices and complaints are never answered automatically. Neither is anyone who wrote back after their company unsubscribed.</p>],
        ["Safe sending", <><p>Emails go one by one from your own mailboxes, on weekdays, in each lead&apos;s morning. New mailboxes start with a few emails a day and grow over several weeks.</p><p>SPF, DKIM and DMARC are checked every day. A mailbox that fails them is held to 10 cold emails a day, and one with too many bounces pauses itself and alerts you.</p></>],
        ["Unsubscribes that stick", <p key="5">Every cold email has an unsubscribe link (also the one-click kind Gmail and Yahoo show) and your postal address. An opt-out stops every campaign in your account for that person, straight away.</p>],
        ["Real addresses only", <p key="6">Emails come from the company&apos;s own website, its public listings or job posts. AdxLead never guesses or builds an address, and an address that bounces is never used again.</p>],
        ["One conversation at a time", <p key="7">A company only gets one cold sequence at a time, even if several campaigns found it.</p>],
        ["Bulk email only for people who said yes", <p key="8">Only leads who replied or paid can be added to your Mailchimp or Brevo list. Leads that were only found can never be.</p>],
      ]}
    />
  );
}
