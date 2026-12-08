/** Send an event to Google Tag Manager on the public website (GTM only runs there, after consent where needed).
 *  Never pass personal data (names, emails) as parameters. */
export function track(event: string, params: Record<string, string> = {}) {
  try {
    const w = window as unknown as { dataLayer?: Record<string, unknown>[] };
    w.dataLayer = w.dataLayer || [];
    w.dataLayer.push({ event, ...params });
  } catch {}
}
