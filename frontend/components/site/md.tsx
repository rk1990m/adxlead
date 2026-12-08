/** Tiny renderer for the help guides' text: "## " headings, "- " bullets, "1. " steps, `code`, [links](/path). Content is ours, not user input. */
function inline(text: string) {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)\s]+\))/g).map((part, i) => {
    if (part.startsWith("`")) return <code key={i}>{part.slice(1, -1)}</code>;
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) return <strong key={i} className="font-semibold text-ink">{part.slice(2, -2)}</strong>;
    const link = part.match(/^\[([^\]]+)\]\(([^)\s]+)\)$/);
    if (link) {
      const external = /^https?:\/\//.test(link[2]);
      return <a key={i} href={link[2]} {...(external ? { target: "_blank", rel: "noopener noreferrer" } : {})}>{link[1]}</a>;
    }
    return part;
  });
}

const cells = (line: string) => line.replace(/^\|/, "").replace(/\|$/, "").split("|").map((c) => c.trim());

/** A markdown table: first row is the header; centred, first column left-aligned, data columns centred. */
function Table({ rows, k }: { rows: string[]; k: number }) {
  const [head, ...body] = rows.filter((r) => !/^\|?\s*:?-{2,}/.test(r)).map(cells);
  return (
    <div key={k} className="not-prose my-8 overflow-x-auto">
      <table className="mx-auto w-full max-w-2xl border-collapse text-[15px]">
        <thead><tr className="border-b border-line-strong">{head.map((h, i) => <th key={i} scope="col" className={`px-3 py-2.5 font-semibold ${i ? "!text-center" : "!text-left"}`}>{inline(h)}</th>)}</tr></thead>
        <tbody>{body.map((r, j) => <tr key={j} className="border-b border-line">{r.map((c, i) => i ? <td key={i} className="px-3 py-2.5 !text-center">{inline(c)}</td> : <th key={i} scope="row" className="px-3 py-2.5 !text-left font-medium">{inline(c)}</th>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

export function Md({ text }: { text: string }) {
  const out: React.ReactNode[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  let table: string[] | null = null;
  const flush = () => {
    if (table) { out.push(<Table key={out.length} k={out.length} rows={table} />); table = null; }
    if (!list) return;
    const items = list.items.map((x, i) => <li key={i}>{inline(x)}</li>);
    out.push(list.ordered ? <ol key={out.length}>{items}</ol> : <ul key={out.length}>{items}</ul>);
    list = null;
  };
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    const step = line.match(/^\d+\.\s+(.*)$/);
    if (!line) { flush(); continue; }
    if (line.startsWith("|")) { if (list) flush(); (table ||= []).push(line); continue; }
    if (table) flush();
    if (line.startsWith("## ")) { flush(); out.push(<h2 key={out.length}>{line.slice(3)}</h2>); continue; }
    if (line.startsWith("### ")) { flush(); out.push(<h3 key={out.length}>{line.slice(4)}</h3>); continue; }
    if (line.startsWith("> ")) { flush(); out.push(<blockquote key={out.length}>{inline(line.slice(2).replaceAll("\\n", "\n"))}</blockquote>); continue; }
    if (line.startsWith("- ") || step) {
      const ordered = !!step;
      if (!list || list.ordered !== ordered) { flush(); list = { ordered, items: [] }; }
      list.items.push(step ? step[1] : line.slice(2));
      continue;
    }
    flush();
    out.push(<p key={out.length}>{inline(line)}</p>);
  }
  flush();
  return <>{out}</>;
}
