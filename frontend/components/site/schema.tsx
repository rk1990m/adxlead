import generated from "./plans.generated.json";

/** JSON-LD helpers for the public site. Every fact here is also visible on the page it describes. */
export const SITE = "https://adxlead.com";
export const ORG_DESCRIPTION = "AdxLead is an AI sales agent for agencies and B2B sellers. Its outbound agent finds businesses that need what you sell and emails them from your own mailbox; its inbound agent answers people who contact you first. Both follow up, sort replies and send proposals with a payment link.";

export function JsonLd({ data }: { data: object }) {
  return <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(data).replace(/</g, "\\u003c") }} />;
}

export const orgAndSite = {
  "@context": "https://schema.org",
  "@graph": [
    { "@type": "Organization", "@id": `${SITE}/#org`, name: "AdxLead", url: SITE, logo: `${SITE}/icon.svg`, description: ORG_DESCRIPTION,
      areaServed: "Worldwide", foundingLocation: { "@type": "Country", name: "India" } },
    { "@type": "WebSite", "@id": `${SITE}/#website`, name: "AdxLead", url: SITE, publisher: { "@id": `${SITE}/#org` }, inLanguage: "en" },
  ],
};

export function softwareApp() {
  const prices = generated.plans.map((p) => p.price_usd).filter((n) => n > 0);
  return {
    "@context": "https://schema.org", "@type": "SoftwareApplication", "@id": `${SITE}/#app`, name: "AdxLead",
    applicationCategory: "BusinessApplication", applicationSubCategory: "AI sales agent: outbound lead generation, cold email and inbound lead qualification",
    operatingSystem: "Web browser", url: SITE, description: ORG_DESCRIPTION, publisher: { "@id": `${SITE}/#org` },
    offers: { "@type": "AggregateOffer", priceCurrency: "USD", lowPrice: Math.min(...prices), highPrice: Math.max(...prices),
      offerCount: prices.length, url: `${SITE}/pricing` },
  };
}

export const faqPage = (faq: readonly (readonly [string, string])[]) => ({
  "@context": "https://schema.org", "@type": "FAQPage",
  mainEntity: faq.map(([q, a]) => ({ "@type": "Question", name: q, acceptedAnswer: { "@type": "Answer", text: a } })),
});

export const breadcrumbs = (items: [string, string][]) => ({
  "@context": "https://schema.org", "@type": "BreadcrumbList",
  itemListElement: items.map(([name, path], i) => ({ "@type": "ListItem", position: i + 1, name, item: SITE + path })),
});
