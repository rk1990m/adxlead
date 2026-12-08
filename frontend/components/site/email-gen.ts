/** Template-based email writer for the free generator and the demo. Runs in the browser; no AI, nothing sent.
 *  It only uses what the visitor typed, so it can't invent facts about anyone. */
export type GenInput = { service: string; buyer: string; signal: string; myName: string; myCompany: string; leadQuestion: string };

const clean = (s: string, max = 120) => s.replace(/[\r\n]+/g, " ").replace(/\s+/g, " ").trim().slice(0, max);
const lower = (s: string) => (s ? s.charAt(0).toLowerCase() + s.slice(1) : s);
const strip = (s: string) => s.replace(/[.!?]+$/, "");

export function outboundEmail(i: GenInput) {
  const service = strip(clean(i.service)) || "your service";
  const buyer = strip(clean(i.buyer)) || "businesses like yours";
  const signal = strip(clean(i.signal, 160));
  const subject = signal ? `Quick question about ${signal.split(" ").slice(0, 5).join(" ")}` : `${service} for ${buyer}`;
  const line = signal
    ? `I noticed ${lower(signal)}. We help ${lower(buyer)} with ${lower(service)}, so it gets sorted without taking up your week.`
    : `I'm writing because we help ${lower(buyer)} with ${lower(service)}, so it gets sorted without taking up your week.`;
  const body = [
    "Hi {first_name},",
    "",
    line,
    "",
    "Would it be useful if I sent a short example of what that would look like for {company}?",
    "",
    clean(i.myName) || "{my_name}",
    clean(i.myCompany) || "{my_company}",
    "{postal_address}",
    "Not interested? Reply \"no\" and I won't write again.",
  ].join("\n");
  return { subject, body };
}

export function inboundReply(i: GenInput) {
  const service = strip(clean(i.service)) || "this";
  const q = strip(clean(i.leadQuestion, 200));
  const body = [
    "Hi {first_name},",
    "",
    q ? `Thanks for getting in touch about ${lower(q)}.` : `Thanks for getting in touch about ${lower(service)}.`,
    "To give you an accurate answer, one quick question: what would you most like to have in place, and by when?",
    "",
    "Once I know that, I'll send you a clear price and next steps the same day.",
    "",
    clean(i.myName) || "{my_name}",
    clean(i.myCompany) || "{my_company}",
  ].join("\n");
  return { subject: "Re: your enquiry", body };
}

export function proposalPreview(i: GenInput) {
  const service = strip(clean(i.service)) || "Your service";
  return {
    title: `Proposal: ${service}`,
    lines: [[service, "{your price}"], ["Discount (only if you offer one)", "{optional}"], ["Total", "{total}"]] as [string, string][],
    note: "The client opens it on your own link domain and pays with your Stripe or Razorpay payment link.",
  };
}
