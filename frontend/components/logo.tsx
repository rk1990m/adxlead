export function Logo({ className = "size-7", color = "var(--color-post)" }: { className?: string; color?: string }) {
  return (
    <svg viewBox="0 0 28 28" className={`${className} shrink-0`} aria-hidden>
      <rect width="28" height="28" rx="7" fill={color} />
      <path d="M7 19.5 12 8h4l5 11.5h-3.4l-1-2.5h-5.2l-1 2.5H7Zm5.4-5.2h3.2L14 10.2l-1.6 4.1Z" fill="#fff" />
    </svg>
  );
}
