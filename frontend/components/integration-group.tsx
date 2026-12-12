"use client";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, ChevronDown, CircleDashed, TriangleAlert } from "lucide-react";
import { api } from "@/lib/api";
import { useRememberedOpen } from "@/lib/hooks";
import { Badge, Button, Field, Input, Panel, PasswordInput, cx } from "@/components/ui";
import { useConfirm, useToast } from "@/components/ui/feedback";
import { Guide, type GuideText } from "@/components/ui/fold";

export type KeyField = { name: string; label: string; help: string; secret: boolean; group: string; value: string | null; is_set: boolean; masked: string | null; unreadable: boolean };

const GROUP_TEST: Record<string, { id: string; label: string }[]> = {
  AI: [{ id: "ai", label: "Test AI keys" }],
  Email: [{ id: "email", label: "Send test email" }, { id: "inbox", label: "Test inbox" }],
  Payments: [{ id: "razorpay", label: "Test Razorpay" }],
};
/** Plain instructions inside each group: what it is for, how to fill it, what is optional. */
const GROUP_GUIDE: Record<string, GuideText> = {
  AI: {
    what: "The AI writes emails, checks if a lead fits and reads replies.",
    steps: ["Open the website named under each key, create an API key and paste it here.", "A Claude key is enough to start. The other keys are backups if Claude fails.", "Leave the model fields empty to use the defaults."],
    note: "Press Test AI keys after saving to check they work.",
  },
  Email: {
    what: "Your main mailbox. It sends emails and reads the replies people send back.",
    steps: [
      "Press Set up (or Edit).",
      "SMTP server and port: the sending server of your email provider. Gmail and Google Workspace: smtp.gmail.com and 587. Hostinger: smtp.hostinger.com and 465.",
      "Email login and From address: your full email address.",
      "Email app password: for Gmail, turn on 2-Step Verification in your Google account, then create an App password and paste it here. Other providers: your mailbox password.",
      "IMAP server and port: the reading server, for example imap.gmail.com and 993.",
      "Save, then press Send test email and Test inbox.",
    ],
    note: "From name is the name people see, for example Priya from Sharma Exports.",
  },
  Alerts: {
    what: "Where we tell you about replies that need you, and send the daily report.",
    steps: ["Your email for alerts: the address you read every day.", "Slack webhook: only if you want the same alerts in a Slack channel."],
    note: "The Slack webhook is optional and must start with https://hooks.slack.com/.",
  },
  Payments: {
    what: "Makes Razorpay payment links on your proposals, so clients can pay online.",
    steps: ["In Razorpay: Account and Settings, API keys, Generate key.", "Copy the Key ID and the Key Secret and paste them here.", "Save, then press Test Razorpay."],
    note: "Optional. Each campaign can also use Stripe, its own payment link or bank transfer instead.",
  },
  Website: {
    what: "Your own link address. Unsubscribe, report, proposal and payment links in your emails open on it, so they show your domain and not ours.",
    steps: [
      "Pick an address on your own domain, for example https://link.yourbusiness.com.",
      "Add the DNS record shown below where you bought your domain.",
      "Put the address in Public address and save.",
      "Press Check again until it says it works.",
    ],
    note: "Dashboard address is optional. Leave it empty unless you open this app on a different address.",
  },
  "Lead data keys": {
    what: "Your own keys for finding and checking leads. With your own key, your searches, website reads and address checks run on your account with that service, and its limits are yours.",
    steps: [
      "Google Places: finds businesses on Google Maps. Google Cloud console, a project with Places API (New) on, Credentials, Create API key.",
      "Firecrawl: reads business websites for you, so the sites see Firecrawl and not our server. firecrawl.dev, API Keys (starts with fc-).",
      "Reoon or ZeroBounce: checks each address before the first email, so fewer emails bounce. Reoon is used first when both are saved.",
      "Press Set up, paste only the keys you have and save. Each key shows only its last characters after saving.",
    ],
    note: "All optional. A service you leave empty uses what your plan includes. You pay those services directly for what your keys use; the counts below show what each key was used for.",
  },
  Optional: {
    what: "Extra data sources that add more leads and facts.",
    steps: ["Open the website named under each key, create a key and paste it here."],
    note: "All optional. Leave them empty if you don't use them.",
  },
};

/** One group of keys from Settings (AI, Email, Payments...): shows what is set, edit, test, disconnect.
 *  collapsible: the header (name, status, buttons) always shows and the saved values open and close on a click;
 *  closed by default unless a value has to be entered again, and this browser remembers the choice. */
export function IntegrationGroup({ group, fields, collapsible = false, guide }: { group: string; fields: KeyField[]; collapsible?: boolean; guide?: GuideText }) {
  const qc = useQueryClient();
  const toast = useToast();
  const confirm = useConfirm();
  const [editing, setEditing] = useState(false);
  const [vals, setVals] = useState<Record<string, string>>({});
  const allOptional = group === "Lead data keys";      // every key in it is optional: one saved key = connected
  const connected = allOptional ? fields.some((f) => f.is_set) : fields.filter((f) => !f.help.toLowerCase().includes("optional") || f.is_set).every((f) => f.is_set) && fields.some((f) => f.is_set);
  const anySet = fields.some((f) => f.is_set);
  const broken = fields.some((f) => f.unreadable);
  const [remembered, setOpen] = useRememberedOpen(`group:${group}`, broken);
  const open = !collapsible || editing || remembered || broken;
  const bodyId = `group-${group.replace(/[^a-z0-9]+/gi, "-").toLowerCase()}`;

  function startEdit() {
    setVals(Object.fromEntries(fields.map((f) => [f.name, f.secret ? "" : f.value || ""])));
    setEditing(true);
  }
  const save = useMutation({
    mutationFn: () => api.put<{ changed: number }>("/settings/keys", vals),
    onSuccess: () => { toast.success(`${group} settings saved.`); setEditing(false); qc.invalidateQueries({ queryKey: ["settings"] }); qc.invalidateQueries({ queryKey: ["link-dns"] }); },
    onError: toast.error,
  });
  const clear = useMutation({
    mutationFn: () => api.put("/settings/keys", { clear: fields.map((f) => f.name) }),
    onSuccess: () => { toast.success(`${group} disconnected.`); qc.invalidateQueries({ queryKey: ["settings"] }); },
    onError: toast.error,
  });
  const test = useMutation({
    mutationFn: (what: string) => api.post<{ ok: boolean; message: string }>(`/settings/test/${what}`),
    onSuccess: (r) => toast.success(r.message),
    onError: toast.error,
  });

  return (
    <Panel title={<span className="flex items-center gap-2">
      {collapsible ? (
        <button type="button" aria-expanded={open} aria-controls={bodyId} disabled={editing || broken} onClick={() => setOpen(!open)}
          className="-my-1 -ml-1 flex items-center gap-1.5 rounded-md px-1 py-1 text-left hover:bg-sunken focus-visible:outline-2 disabled:hover:bg-transparent">
          <ChevronDown className={cx("size-4 text-muted transition-transform", !open && "-rotate-90")} aria-hidden />{group}
        </button>
      ) : group}
      {broken ? <Badge tone="bg-danger-tint text-danger"><TriangleAlert className="size-3" /> Re-enter</Badge>
        : connected ? <Badge tone="bg-pine-tint text-pine"><CheckCircle2 className="size-3" /> Connected</Badge>
        : anySet ? <Badge tone="bg-amber-tint text-amber">Partly set up</Badge>
        : <Badge tone="bg-sunken text-muted"><CircleDashed className="size-3" /> Not set up</Badge>}</span>}
      action={!editing && <div className="flex flex-wrap justify-end gap-1.5">
        {anySet && (GROUP_TEST[group] || []).map((t) => <Button key={t.id} size="sm" loading={test.isPending && test.variables === t.id} onClick={() => test.mutate(t.id)}>{t.label}</Button>)}
        <Button size="sm" variant={anySet ? "secondary" : "primary"} onClick={startEdit}>{anySet ? "Edit" : "Set up"}</Button>
      </div>}>
      {open && <div id={bodyId}>
      {(guide || GROUP_GUIDE[group]) && <Guide guide={guide || GROUP_GUIDE[group]} />}
      {editing ? (
        <form onSubmit={(e) => { e.preventDefault(); save.mutate(); }} className="space-y-3">
          {fields.map((f) => (
            <Field key={f.name} label={f.label} htmlFor={f.name} hint={f.secret && f.is_set ? `Saved (${f.masked}). Leave empty to keep it.` : f.help}>
              {f.secret ? <PasswordInput id={f.name} name={`key-${f.name}`} autoComplete="new-password" data-1p-ignore data-lpignore="true" value={vals[f.name] || ""} onChange={(e) => setVals({ ...vals, [f.name]: e.target.value })} />
                : <Input id={f.name} name={`key-${f.name}`} autoComplete="off" data-1p-ignore data-lpignore="true" value={vals[f.name] || ""} onChange={(e) => setVals({ ...vals, [f.name]: e.target.value })} />}
            </Field>
          ))}
          <div className="flex flex-wrap gap-2 pt-1">
            <Button type="submit" variant="primary" loading={save.isPending}>Save</Button>
            <Button type="button" onClick={() => setEditing(false)}>Cancel</Button>
            {anySet && <Button type="button" variant="ghost" className="ml-auto text-danger" loading={clear.isPending}
              onClick={async () => { if (await confirm({ title: `Disconnect ${group}?`, body: "Every saved value in this group is deleted. The agents stop using it until you set it up again.", confirm: "Disconnect", danger: true })) { setEditing(false); clear.mutate(); } }}>Disconnect</Button>}
          </div>
        </form>
      ) : (
        <dl className="grid gap-x-6 gap-y-1.5 text-[13px] sm:grid-cols-2">
          {fields.map((f) => (
            <div key={f.name} className="flex min-w-0 justify-between gap-3 border-b border-line/70 py-1">
              <dt className="truncate text-muted">{f.label}</dt>
              <dd className={cx("num truncate", !f.is_set && "text-faint")}>{f.unreadable ? <span className="text-danger">can&apos;t be read</span> : f.secret ? (f.is_set ? f.masked : "Not set") : f.value || "Not set"}</dd>
            </div>
          ))}
        </dl>
      )}
      {group === "Website" && <LinkDns />}
      </div>}
    </Panel>
  );
}

type LinkDnsData = { server_ips: string[]; host: string; record: { type: string; name: string; domain: string; value: string }; found_ips: string[]; points: boolean | null; https?: boolean | null };

/** The DNS record that makes the user's own domain serve the links in their emails, and whether it works yet.
 *  With campaignId: that campaign's own link address (a second business on its own domain). */
export function LinkDns({ campaignId }: { campaignId?: number } = {}) {
  const toast = useToast();
  const q = useQuery({ queryKey: ["link-dns", campaignId ?? 0], queryFn: () => api.get<LinkDnsData>(`/settings/link-dns${campaignId ? `?campaign=${campaignId}` : ""}`) });
  if (!q.data) return null;
  const d = q.data;
  const copy = (v: string) => navigator.clipboard?.writeText(v).then(() => toast.success("Copied."), () => undefined);
  const rows: [string, string, boolean][] = [["Type", d.record.type, false], ["Name / Host", d.record.name, true], ["Value / Points to", d.record.value || "Your server's public IP (ask your hosting provider)", !!d.record.value], ["TTL", "Automatic (or 3600)", false]];
  return (
    <section aria-labelledby="link-dns-title" className="mt-5 rounded-[var(--radius-control)] border border-line bg-sunken/50 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id="link-dns-title" className="text-[14px] font-semibold">Add this to your website&apos;s DNS</h3>
        {d.points === true && d.https === false ? <Badge tone="bg-amber-tint text-amber"><TriangleAlert className="size-3" /> {d.host} points here, being set up</Badge>
          : d.points === true ? <Badge tone="bg-pine-tint text-pine"><CheckCircle2 className="size-3" /> {d.host} works</Badge>
          : d.points === false ? <Badge tone="bg-amber-tint text-amber"><TriangleAlert className="size-3" /> {d.host} doesn&apos;t point here yet</Badge> : null}
      </div>
      <p className="mt-1 max-w-[72ch] text-[13px] text-muted">
        Links in your emails must open on your own domain{d.record.domain ? <> (<span className="font-medium text-ink">{d.record.domain}</span>)</> : null}. Add one record where you bought the domain (GoDaddy, Hostinger, Namecheap, Cloudflare...), in DNS settings:
      </p>
      <dl className="mt-3 grid max-w-xl grid-cols-[auto_1fr] gap-x-6 gap-y-1.5 text-[13px]">
        {rows.map(([k, v, c]) => (
          <div key={k} className="contents">
            <dt className="text-muted">{k}</dt>
            <dd className="num flex items-center gap-2 font-medium">{v}{c && <button type="button" onClick={() => copy(v)} className="text-[12px] font-normal text-pine underline underline-offset-2">Copy</button>}</dd>
          </div>
        ))}
      </dl>
      <ol className="mt-3 list-decimal space-y-0.5 pl-5 text-[13px] text-muted">
        <li>Add the record above. Use a sub-name like &quot;link&quot;, so your main website is not touched.</li>
        <li>Put the full address in {campaignId ? "Link address above" : "Public address"}, e.g. https://link.{d.record.domain || "yourbusiness.com"}, and save.</li>
        <li>Wait 5 to 30 minutes, then press Check again. Start cold emails only when it says it works.</li>
      </ol>
      {d.points === true && d.https === false && <p className="mt-2 text-[12.5px] text-amber">The DNS is right. We&apos;ve been told to switch on {d.host} on our side; it usually works within a day. Press Check again later.</p>}
      {d.points === false && d.found_ips.length > 0 && <p className="mt-2 text-[12.5px] text-amber">{d.host} points to {d.found_ips.join(", ")} now. Change it to {d.record.value || "your server's IP"}.</p>}
      <Button size="sm" className="mt-3" loading={q.isFetching} onClick={() => q.refetch()}>Check again</Button>
    </section>
  );
}

