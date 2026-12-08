/** 1200x630 cover drawn for each post from its title (rendered once, in the post header only).
 *  Slate tile, the lavender arrow from the logo, the title in Sora. Decorative text is the post title itself. */
function lines(title: string, max = 26) {
  const out: string[] = [];
  let cur = "";
  for (const w of title.split(/\s+/)) {
    if ((cur + " " + w).trim().length > max && cur) { out.push(cur); cur = w; } else cur = (cur + " " + w).trim();
  }
  if (cur) out.push(cur);
  return out.slice(0, 5);
}

export function BlogCover({ title, kicker }: { title: string; kicker: string }) {
  const ls = lines(title);
  const size = ls.length > 4 ? 52 : 60;
  return (
    <svg viewBox="0 0 1200 630" role="img" aria-label={title} className="h-auto w-full rounded-lg" preserveAspectRatio="xMidYMid meet">
      <rect width="1200" height="630" fill="#2f3a4a" />
      <path d="M760 520 L1080 200" stroke="#b9a7ff" strokeWidth="34" strokeLinecap="round" opacity="0.9" />
      <path d="M960 200 H1080 V320" stroke="#b9a7ff" strokeWidth="34" strokeLinecap="round" strokeLinejoin="round" fill="none" opacity="0.9" />
      <path d="M760 240 L900 380" stroke="#f5f5fa" strokeWidth="34" strokeLinecap="round" opacity="0.18" />
      <text x="80" y="110" fill="#b9a7ff" fontFamily="Sora Variable, Sora, sans-serif" fontSize="26" fontWeight="600">{kicker}</text>
      {ls.map((l, i) => (
        <text key={i} x="80" y={190 + i * (size + 14)} fill="#ffffff" fontFamily="Sora Variable, Sora, sans-serif" fontSize={size} fontWeight="600">{l}</text>
      ))}
      <text x="80" y="570" fill="#f5f5fa" fontFamily="Sora Variable, Sora, sans-serif" fontSize="26" fontWeight="600" opacity="0.85">AdxLead</text>
    </svg>
  );
}
