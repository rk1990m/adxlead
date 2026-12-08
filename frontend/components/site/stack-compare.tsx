/** One comparison table: AdxLead vs a typical tool stack vs an enterprise AI SDR.
 *  Prices of other products are taken from their own public pricing pages (checked 8 December 2026) and are
 *  linked under the table. Update CHECKED and the rows when they change. */
export const CHECKED = "8 December 2026";

const COLS = ["AdxLead", "Typical tool stack", "Enterprise AI SDR"] as const;
const SUB = ["$49 to $399 a month", "Apollo + Instantly + a CRM + Stripe", "For example 11x Alice"] as const;

export const STACK_ROWS: [string, string, string, string][] = [
  ["Price", "$49, $149 or $399 a month, monthly, cancel any time", "From about $96 a month for one seat (Apollo Basic $49 a seat billed yearly, Instantly Growth $47), plus a CRM", "From $36,000 a year, billed yearly"],
  ["Finds the leads", "Google Maps, job boards, hiring and funding news, your own list", "Apollo's contact database", "Included"],
  ["Email addresses", "Only addresses published on the company's own site or a public listing", "Database records", "Included"],
  ["Sends from", "Your own mailboxes", "Your own mailboxes (Instantly)", "Mailboxes managed by 11x"],
  ["Inbound leads", "Website forms and email inquiries answered and qualified", "Not covered by these tools", "A separate product (Julian), priced separately"],
  ["Proposals and payment links", "Built in, with your Stripe or Razorpay account", "Made by hand in other tools", "Not listed on the pricing page"],
  ["Approval before sending", "On by default for every new campaign", "You set it up yourself", "Ask the vendor"],
  ["Indian rupees", "Yes, ₹1,999 to ₹16,999 a month with Razorpay", "No", "No"],
];

const SOURCES: [string, string][] = [
  ["Apollo pricing", "https://www.apollo.io/pricing"],
  ["Instantly pricing", "https://instantly.ai/pricing"],
  ["11x Alice pricing", "https://11x.ai/products/alice/pricing"],
];

export function StackCompare({ caption = "AdxLead compared with a tool stack and an enterprise AI SDR" }: { caption?: string }) {
  return (
    <div className="mx-auto max-w-5xl">
      <div className="overflow-x-auto rounded-lg border border-line bg-white">
        <table className="w-full min-w-[720px] text-[15px]">
          <caption className="sr-only">{caption}</caption>
          <thead>
            <tr className="border-b border-line">
              <th scope="col" className="w-[18%] px-4 py-4 text-left font-medium text-muted"><span className="sr-only">What</span></th>
              {COLS.map((c, i) => (
                <th key={c} scope="col" className={`px-4 py-4 text-center align-bottom ${i === 0 ? "bg-post-tint/60" : ""}`}>
                  <span className="block text-[16px] font-semibold">{c}</span>
                  <span className="mt-0.5 block text-[13px] font-normal text-muted">{SUB[i]}</span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {STACK_ROWS.map(([what, ...cells]) => (
              <tr key={what}>
                <th scope="row" className="px-4 py-3.5 text-left align-top font-medium">{what}</th>
                {cells.map((c, i) => <td key={i} className={`px-4 py-3.5 text-center align-top ${i === 0 ? "bg-post-tint/60" : "text-muted"}`}>{c}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="mt-3 text-[13px] text-muted">
        Other products&apos; prices from their own pricing pages, checked {CHECKED}:{" "}
        {SOURCES.map(([t, u], i) => <span key={u}><a href={u} rel="nofollow noopener" target="_blank" className="underline underline-offset-2">{t}</a>{i < SOURCES.length - 1 ? ", " : "."}</span>)}
        {" "}Stripe and Razorpay charge their own payment fees in every option.
      </p>
    </div>
  );
}
