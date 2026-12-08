/** Shared frame for sign-in, sign-up, verify and password pages (no tracking, no site chrome). */
import { Wordmark } from "@/components/logo";
export function AuthLayout({ title, subtitle, children }: { title: string; subtitle?: string; children: React.ReactNode }) {
  return (
    <main className="grid min-h-screen lg:grid-cols-[1fr_minmax(420px,520px)]">
      <section className="hidden flex-col justify-between bg-post p-10 text-white lg:flex">
        <a href="/" className="flex items-center text-white" aria-label="AdxLead home"><Wordmark className="text-[22px]" accent="#b9a7ff" bg="var(--color-post)" /></a>
        <div className="max-w-[460px]">
          <p className="text-[30px] font-semibold leading-[1.15] tracking-[-0.02em]">Find better leads. Automate your sales. Close more deals.</p>
          <ol className="mt-8 space-y-3 text-[14px] text-white/80">
            {["Finds companies that need you", "Audits their website and finds the decision maker", "Writes and sends personal emails, then follows up",
              "Answers replies and books calls", "Sends the proposal and payment link"].map((s, i) => (
              <li key={s} className="flex gap-3"><span className="num w-5 text-white/50">{i + 1}</span>{s}</li>
            ))}
          </ol>
        </div>
        <p className="text-[12px] text-white/50">adxlead.com</p>
      </section>
      <section className="flex items-center justify-center p-6">
        <div className="w-full max-w-[380px]">
          <h1 className="text-[22px] font-semibold tracking-[-0.015em]">{title}</h1>
          {subtitle && <p className="mb-6 mt-1 text-sm text-muted">{subtitle}</p>}
          {children}
        </div>
      </section>
    </main>
  );
}
