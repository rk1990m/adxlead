import Link from "next/link";

export default function NotFound() {
  return (
    <main className="grid min-h-dvh place-items-center bg-canvas px-6">
      <div className="max-w-sm text-center">
        <p className="num text-[13px] font-medium text-pine">404</p>
        <h1 className="mt-2 text-[22px] font-semibold tracking-[-0.015em]">This page doesn&apos;t exist</h1>
        <p className="mt-2 text-[13.5px] text-muted">The link may be old, or the lead or proposal was deleted.</p>
        <Link href="/overview" className="mt-5 inline-flex h-9 items-center rounded-[var(--radius-control)] bg-pine px-3.5 text-sm font-medium text-white hover:bg-pine-deep">Go to Overview</Link>
      </div>
    </main>
  );
}
