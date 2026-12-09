import generated from "./plans.generated.json";

// Copy for the public website. Plain words, nothing invented: every claim here is something the product does today.
// Examples are marked as examples on the page.

export type Solution = {
  slug: string; menu: string; title: string; headline: string; intro: string;
  buyers: string; signals: string[]; angle: string; sources: string[];
  example: { to: string; subject: string; body: string; reply: string };
  faq: [string, string][];
  /** Optional, for "any business" pages: an EXAMPLE sales plan (label, rows), the goal, the inbound side and honest limits. */
  plan?: { label: string; rows: [string, string][] };
  goal?: string;
  inbound?: string;
  limits?: string[];
};

/** The Sales Plan in plain words (home and features). Keep true to salesagent/salesplan.py. No numbers. */
export const SALES_PLAN = {
  title: "Works for any business that sells to businesses",
  text: "Add your website and describe your business in your own words. AdxLead drafts a sales plan: who buys from you, where to find them, who to write to, how to tell a good buyer from their website, what the first email talks about and what you want them to do next. You correct it and approve it, and finding, checking, writing and replying all follow that plan.",
  points: [
    "Buyer types and countries, with Google Maps searches in the local language too",
    "Who to email: the owner, the purchase manager or the role you pick",
    "Fit words and not-a-fit rules, checked on each buyer's own website",
    "Signs they need it now, and the goal: a quote, a sample or a meeting",
    "Emails use only facts you or your website stated",
    "It learns which buyer types and countries reply and suggests changes; you decide",
  ],
  limits: "What it doesn't do: no customs import or export data (those are paid services), no cold email to consumers (businesses that sell to consumers get the inbound agent only), and prohibited offers stay blocked.",
};

/** Limits every "any business" page states. */
const COMMON_LIMITS = {
  customs: "No customs import or export shipment data. Those are paid services; if you have such a list, import it as a CSV.",
  consumers: "No cold email to consumers. People who buy for themselves can only reach you through the inbound agent.",
  facts: "Emails only state what you or your website said: prices, certificates, capacity and delivery times come from you, never from the AI.",
  prohibited: "Offers on the acceptable-use list stay blocked, whatever the plan says.",
};
const PLAN_LABEL = "Example: a plan AdxLead could draft for a business like this. It is not a customer story; your own plan is drafted from your website and your words, and you correct it before approving.";

export const SOLUTIONS: Solution[] = [
  {
    slug: "developers-it-services", menu: "Developer and IT services",
    title: "Lead generation for developer and IT firms",
    headline: "Find companies that are hiring developers right now, and offer them yours.",
    intro: "A company posting a React or Python job has a need today. AdxLead finds those posts on job boards and hiring threads, works out the role and the tech stack, finds a person to write to, and sends a short email about that role, not a generic pitch.",
    buyers: "Staff augmentation firms, dedicated team providers, outsourcing and offshore development companies.",
    signals: ["Open developer roles on Indeed, ZipRecruiter and remote job boards", "Hiring threads such as Hacker News Who is hiring", "Recently funded startups (funding news)", "The tech stack on their website (React, Next.js, Shopify, WordPress...)"],
    angle: "The first email names the role they are hiring for and offers a vetted developer who can start soon. No website criticism.",
    sources: ["Job boards", "Hiring threads", "Funding news", "Your own list (CSV)"],
    example: {
      to: "Head of Engineering, a SaaS company hiring a React developer",
      subject: "Your React developer opening",
      body: "Hi Sam,\n\nI saw you're hiring a senior React developer. While you interview, we can place a vetted React and Next.js developer with your team, usually within a week, on a monthly plan you can pause.\n\nWorth a 15-minute call this week?",
      reply: "We're still interviewing. Can you send two profiles?",
    },
    faq: [
      ["Which countries does it search?", "The ones you choose in the campaign, for example the US, the UK and Australia. Job boards are searched per country."],
      ["Does it email recruiters?", "It looks for engineering leaders and founders first. If only a careers or hiring address is public, it uses that, and moves to a named person when one is found."],
    ],
  },
  {
    slug: "web-design-agencies", menu: "Web design agencies",
    title: "Lead generation for web design agencies",
    headline: "Find businesses with a slow or broken website, and show them what to fix.",
    intro: "AdxLead searches Google Maps for the kind of business you build sites for, checks each website (speed on a phone, HTTPS, missing basics), and writes to the owner about what it found. The email links a short report they can open, so your first message is useful on its own.",
    buyers: "Web design and development agencies, freelancers who sell websites, redesign specialists.",
    signals: ["Website slow on a phone or not mobile-friendly", "No HTTPS, broken pages, missing contact or booking", "No website at all on Google Maps", "Old platform or copyright year"],
    angle: "The first email points to one or two real problems on their site and links a free report. Short, specific, no hard sell.",
    sources: ["Google Maps", "Your own list (CSV)", "Clutch and G2 exports"],
    example: {
      to: "Owner, a physiotherapy clinic in Austin",
      subject: "Your booking page on phones",
      body: "Hi Maria,\n\nI tried booking an appointment on your site from my phone and the form was cut off. Your page also takes about 8 seconds to load on mobile. I put the details in a short report: (link)\n\nHappy to fix both. Would that be useful?",
      reply: "Yes, that form has been a problem. What would it cost?",
    },
    faq: [
      ["What does the report show?", "The checks you pick for the campaign: speed on a phone, HTTPS, mobile layout, contact and booking, basic SEO. Only things it measured, nothing invented."],
      ["Can I search my own city?", "Yes. You set the business types and the cities. It searches each pair once and remembers the results for 30 days."],
    ],
  },
  {
    slug: "marketing-seo-agencies", menu: "Marketing and SEO agencies",
    title: "Lead generation for marketing and SEO agencies",
    headline: "Find businesses that are invisible online, and start with what they're missing.",
    intro: "For SEO, ads and social media agencies, AdxLead looks for gaps a business owner can see for themselves: no analytics, missing page titles, no social links, a site Google can't read well. The first email names the gap and what it costs them.",
    buyers: "SEO agencies, PPC and paid social agencies, local marketing agencies, social media managers.",
    signals: ["Missing page titles and descriptions", "No analytics or tag manager installed", "No social media links", "Few or no reviews on Google Maps"],
    angle: "The first email shows one gap with proof from their own site and offers a quick fix or a call.",
    sources: ["Google Maps", "Your own list (CSV)"],
    example: {
      to: "Owner, a dental clinic in Manchester",
      subject: "Your site's Google listing",
      body: "Hi Priya,\n\nYour home page has no title or description, so Google shows a random line of text in search results. There's also no analytics on the site, so you can't see where patients come from.\n\nI can fix both this week. Want me to send what that would look like?",
      reply: "Didn't know that. Send it over.",
    },
    faq: [
      ["Does it promise rankings?", "No. Emails only mention what was found on the site and what you offer. The writer is not allowed to invent numbers or results."],
      ["Can I offer a monthly retainer?", "Yes. Add your price list to the campaign with monthly items, and proposals become subscriptions with Stripe or Razorpay."],
    ],
  },
  {
    slug: "ai-automation-agencies", menu: "AI automation agencies",
    title: "Lead generation for AI automation agencies",
    headline: "Find businesses still doing by hand what you can automate.",
    intro: "AdxLead checks each business for the signs of manual work: no online booking, no chat, a contact form that goes nowhere, slow replies. Your first email names one task you could take off their plate.",
    buyers: "AI automation agencies, chatbot builders, workflow and CRM consultants.",
    signals: ["No online booking or scheduling", "No chat or WhatsApp on the site", "Contact form only, no instant reply", "Hiring for admin or support roles"],
    angle: "The first email describes one manual task you saw and how it could run on its own.",
    sources: ["Google Maps", "Job boards", "Your own list (CSV)"],
    example: {
      to: "Office manager, an accounting firm",
      subject: "Booking calls on your site",
      body: "Hi Tom,\n\nYour site asks people to email to book a consultation, so someone on your team has to reply to each one. A booking page and an automatic first reply would do that for you, day and night.\n\nCould I show you how it would work for your firm?",
      reply: "Possibly. What tools does it use?",
    },
    faq: [
      ["Do I need my own AI keys?", "No. AI is included in every plan."],
      ["Can it answer technical questions in replies?", "It answers simple questions from your own facts. Anything it isn't sure about, or anything about contracts or prices, comes to you."],
    ],
  },
  {
    slug: "b2b-outreach", menu: "B2B email outreach",
    title: "B2B lead search and email outreach",
    headline: "Search for B2B leads, find their emails and reach out without getting flagged.",
    intro: "If you sell to businesses and want to run email outreach yourself, AdxLead does the parts that take time: finding companies, finding a real address on their own site, checking the domain can receive mail, and sending at a safe pace from your own mailboxes.",
    buyers: "B2B service companies, consultants, agencies that run outreach for themselves or for clients.",
    signals: ["Your search terms and locations", "Companies from your own CSV", "Emails found on the company's own website, never guessed", "Domain mail check before anything is sent"],
    angle: "You write the angle; AdxLead personalises each email from what it found about the company.",
    sources: ["Google Maps", "Job boards", "Funding news", "Your own list (CSV)"],
    example: {
      to: "Founder, a logistics startup",
      subject: "Quick question about your ops team",
      body: "Hi Ana,\n\nI noticed you're hiring two operations coordinators. We help logistics teams cut manual tracking work with a simple dashboard your team can use from day one.\n\nWould it help to see it on your own data?",
      reply: "Maybe next month. Can you check back in March?",
    },
    faq: [
      ["Is this bulk email?", "No. Cold emails go one at a time from your own mailbox, inside daily limits. For newsletters to people who agreed, connect Mailchimp or Brevo."],
      ["Where do the emails come from?", "Only from public sources such as the company's own website, Google Maps and job posts. AdxLead never makes up or guesses an address."],
    ],
  },
  {
    slug: "exporters", menu: "Exporters",
    title: "Find importers and buyers abroad for your exports",
    headline: "Find importers, wholesalers and supermarket buyers in the countries you ship to.",
    intro: "Tell AdxLead what you export and where you can ship. It works out who buys it abroad, searches Google Maps in each country (in the local language too), checks each company's website for signs it imports goods like yours, and writes to the owner or purchase manager.",
    buyers: "Exporters of food, spices, textiles, handicrafts, engineering goods and other products sold to businesses abroad.",
    signals: ["Words on their website such as import, wholesale, distributor or your product names", "Company type on Google Maps: importer, wholesaler, distributor, supermarket", "Job posts for purchase or import roles", "A new branch or warehouse mentioned on their site"],
    angle: "The first email names what you export and the facts a buyer checks first: season, grades, packing, minimum order and shipping, only as you stated them.",
    sources: ["Google Maps (per country, local language too)", "Job boards", "Your own list (CSV)"],
    plan: { label: PLAN_LABEL, rows: [
      ["Business", "An exporter of fresh apples from India"],
      ["Buyers", "Fruit importers, wholesale fruit traders, supermarket buying teams"],
      ["Markets", "UAE (Dubai, Sharjah), Bangladesh (Dhaka, Chittagong), Saudi Arabia (Riyadh, Jeddah)"],
      ["Searches", "\"fruit importer\", \"fruit wholesaler\", \"supermarket\" in each city, plus مستورد فواكه in Arabic and ফল আমদানিকারক in Bengali"],
      ["Write to", "Owner, Purchase Manager, Import Manager"],
      ["Good fit", "Their site mentions import, wholesale, fresh produce or cold storage"],
      ["Not a fit", "Single fruit shops, juice bars, other exporters"],
      ["Signs of need now", "Hiring a purchase executive; a new branch or warehouse"],
      ["First email", "Varieties, grades, packing and shipping terms you listed"],
      ["Goal", "A quote request or a sample shipment"],
    ] },
    goal: "A quote request or a sample order. When a buyer asks for prices, the reply uses your own price list; anything custom comes to you.",
    inbound: "Importers who find you and write through your website form or to your inbox get an answer from your facts within minutes, and the first answers of a campaign wait for your approval.",
    limits: [COMMON_LIMITS.customs, "It finds companies that are listed on Google Maps, job boards or your own list. Buyers that are not listed anywhere public won't be found.", COMMON_LIMITS.facts],
    example: {
      to: "Purchase Manager, a fruit importer in Dubai",
      subject: "Indian apples for your next season order",
      body: "Hi Omar,\n\nI saw you import fresh fruit for wholesale in Dubai. We export apples from Himachal, graded and packed in cartons, and ship in reefer containers to the UAE.\n\nWould a price list and a sample box be useful for your next order?",
      reply: "Send the price list. What is your minimum order?",
    },
    faq: [
      ["Can it search in Arabic or other languages?", "Yes. The plan can add searches in each market's own language, next to the English ones, because many businesses are listed on Google Maps in their language."],
      ["Does it use import records?", "No. Customs import and export data comes from paid services and AdxLead doesn't include it. You can import such a list as a CSV if you have one."],
    ],
  },
  {
    slug: "manufacturers", menu: "Manufacturers",
    title: "Find business buyers for what you manufacture",
    headline: "Find the factories, brands and contractors that buy what you make.",
    intro: "Describe what you manufacture and who uses it. AdxLead drafts a plan of the companies that buy it, searches for them by type and city, checks their websites for signs they use products like yours, and writes to the person who buys.",
    buyers: "Manufacturers of packaging, components, furniture, machinery, chemicals, uniforms and other goods sold to businesses.",
    signals: ["Words on their website that show they use what you make", "Company type and city on Google Maps", "Job posts for production, warehouse or purchase roles", "A new plant or unit mentioned on their site, or funding news"],
    angle: "The first email says what you make and the facts a buyer needs to decide whether to ask for a quote: sizes, options, capacity and lead time as you stated them.",
    sources: ["Google Maps", "Job boards", "Funding news", "Your own list (CSV)"],
    plan: { label: PLAN_LABEL, rows: [
      ["Business", "A maker of printed corrugated boxes in Gujarat"],
      ["Buyers", "Food and spice brands, ecommerce sellers with a warehouse, pharma companies"],
      ["Markets", "India (Ahmedabad, Pune, Bengaluru)"],
      ["Searches", "\"food manufacturer\", \"spice company\", \"pharmaceutical company\", \"ecommerce warehouse\" in each city"],
      ["Write to", "Owner, Procurement Head, Plant Manager"],
      ["Good fit", "Their site mentions a factory, a plant, dispatch or retail packs"],
      ["Not a fit", "Other packaging makers, trading-only shops"],
      ["Signs of need now", "Hiring production or warehouse staff; a new unit; funding news"],
      ["First email", "Box sizes, printing options and lead time you listed"],
      ["Goal", "A quote request or a sample"],
    ] },
    goal: "A quote request or a sample. Prices come only from the price list you add to the campaign.",
    inbound: "Requests from your website form, ad forms or email are answered from your facts and moved to a quote; a clear match to your price list can become a proposal you send.",
    limits: [COMMON_LIMITS.facts, "Government and large-company tenders are not searched.", COMMON_LIMITS.customs],
    example: {
      to: "Procurement Head, a spice brand in Pune",
      subject: "Printed boxes for your retail packs",
      body: "Hi Neha,\n\nI saw your spice range is sold in retail packs. We make printed corrugated boxes in Gujarat, in custom sizes, with delivery to Pune.\n\nShall I send sample sizes and a quote for your current packs?",
      reply: "Yes, send samples for our 500 g range.",
    },
    faq: [
      ["Can I sell to other countries too?", "Yes. Add markets to the plan and it searches each one, in the local language where that helps."],
      ["Does it know my capacity and prices?", "Only what you tell it or your website says. The writer may not state a number that isn't in your facts."],
    ],
  },
  {
    slug: "wholesalers-distributors", menu: "Wholesalers and distributors",
    title: "Find shops, restaurants and resellers for your wholesale range",
    headline: "Find the shops, restaurants, clinics and resellers in your area that buy your range.",
    intro: "For wholesalers and distributors, AdxLead searches Google Maps for the kinds of business that reorder what you supply, in the cities you deliver to, checks each one's website, and writes to the owner or purchase manager about your range and delivery.",
    buyers: "Wholesalers and distributors of food, hygiene and cleaning supplies, hardware, stationery, beauty products and other goods.",
    signals: ["Business type and city on Google Maps", "Several branches or a large kitchen, store or clinic", "A new branch opening mentioned on their site", "Job posts for kitchen, housekeeping or store staff"],
    angle: "The first email names your range, the area you deliver to and how ordering works, as you stated them.",
    sources: ["Google Maps (local language too)", "Job boards", "Your own list (CSV)"],
    plan: { label: PLAN_LABEL, rows: [
      ["Business", "A distributor of cleaning and hygiene supplies in Dubai"],
      ["Buyers", "Restaurants, hotels, facility management companies, clinics"],
      ["Markets", "UAE (Dubai, Abu Dhabi, Sharjah)"],
      ["Searches", "\"restaurant\", \"hotel\", \"facility management company\" in each city, plus شركة إدارة مرافق in Arabic"],
      ["Write to", "Owner, Purchase Manager, Operations Manager"],
      ["Good fit", "Several branches, kitchens or housekeeping teams"],
      ["Not a fit", "Home businesses, other suppliers"],
      ["Signs of need now", "A new branch; hiring housekeeping or kitchen staff"],
      ["First email", "Your range, delivery area and how to order"],
      ["Goal", "A first order, then repeat orders"],
    ] },
    goal: "A first order, then repeat orders. Clients who paid can join your own Mailchimp or Brevo list, or get newsletters through AdxLead Bulk.",
    inbound: "Reorders and new enquiries from your website or inbox get an answer from your facts, and a clear match to your price list can become a proposal with a payment link.",
    limits: [COMMON_LIMITS.consumers, COMMON_LIMITS.facts],
    example: {
      to: "Operations Manager, a restaurant group in Abu Dhabi",
      subject: "Cleaning supplies for your kitchens",
      body: "Hi Rashid,\n\nI saw you run several restaurants in Abu Dhabi. We supply kitchen cleaning and hygiene products across the UAE, with delivery to each branch.\n\nCould I send our range and how ordering works?",
      reply: "Send the list. We order every two weeks.",
    },
    faq: [
      ["Can it email shops that sell to the public?", "Yes, the shop itself is a business. It never emails the shop's customers."],
      ["Does it handle repeat orders?", "Replies about reorders are answered from your facts. Subscriptions and repeat billing work with Stripe, Razorpay or reminder emails before each period."],
    ],
  },
  {
    slug: "professional-services", menu: "Professional services",
    title: "Client finding for CA, legal, HR, insurance and consulting firms",
    headline: "Find growing companies that need an accountant, lawyer, HR partner, insurer or consultant.",
    intro: "For CA firms, law firms, HR and payroll providers, insurance advisers and consultants, AdxLead looks for companies of the size and industry you serve, and for signs they need help now, such as hiring for the job you do or new funding. Then it writes about the one service that fits.",
    buyers: "Chartered accountants and accounting firms, law firms, HR and payroll providers, insurance advisers, business consultants.",
    signals: ["Job posts for accountants, HR or compliance roles (they may outsource instead)", "Funding news (new compliance and payroll work)", "Company type, size words and city from Google Maps and their website", "A new office or branch mentioned on their site"],
    angle: "The first email names one service from your website that fits what was found, and asks for a short consultation. No advice in the email.",
    sources: ["Google Maps", "Job boards", "Funding news", "Your own list (CSV)"],
    plan: { label: PLAN_LABEL, rows: [
      ["Business", "A chartered accountancy firm in Pune"],
      ["Buyers", "Startups, small manufacturers, software companies"],
      ["Markets", "India (Pune, Mumbai)"],
      ["Searches", "\"software company\", \"manufacturing company\" in each city; job boards: \"accountant\", \"finance executive\""],
      ["Write to", "Founder, Director, Finance Head"],
      ["Good fit", "A private company with a team page or open roles"],
      ["Not a fit", "Listed large companies, other CA firms"],
      ["Signs of need now", "Hiring an accountant; funding news"],
      ["First email", "Monthly books, GST filing and payroll, as your site describes them"],
      ["Goal", "A consultation"],
    ] },
    goal: "A consultation, booked on your AdxLead booking page or your own booking link.",
    inbound: "Website and email enquiries get a first answer that asks what they need and offers a time to talk. Questions about fees, contracts or legal matters always come to you.",
    limits: ["Emails never give tax, legal or insurance advice; such questions come to you.", "Some professions limit unsolicited marketing. Check your professional body's rules before turning on cold email.", COMMON_LIMITS.consumers],
    example: {
      to: "Founder, a software startup in Pune that is hiring an accountant",
      subject: "Your accountant opening",
      body: "Hi Arjun,\n\nI saw you're hiring an accountant. Some founders at your stage hand monthly books, GST filing and payroll to a CA firm instead. That is what we do for startups in Pune.\n\nWould a 20-minute call to compare help?",
      reply: "Maybe. What would monthly bookkeeping cost for us?",
    },
    faq: [
      ["Will it answer clients' questions?", "Only simple questions about your services, from your own facts. Anything that needs advice, fees outside your list or a contract comes to you."],
      ["Can I target one industry?", "Yes. The plan lists the business types and cities you serve, and the not-a-fit rules leave out the rest."],
    ],
  },
  {
    slug: "real-estate", menu: "Commercial real estate",
    title: "Find tenants for offices, coworking and commercial space",
    headline: "Find growing companies that need office, coworking or warehouse space in your city.",
    intro: "For commercial property, coworking and managed offices, AdxLead looks for companies that are growing in your city: hiring there, newly funded or opening a branch. It writes to the founder or admin head about your space and asks for a visit.",
    buyers: "Coworking and managed office operators, commercial brokers, warehouse and industrial space owners.",
    signals: ["Job posts in your city", "Funding news", "A new office or branch mentioned on their site", "Company type and area from Google Maps"],
    angle: "The first email names your location and the kinds of space and terms you offer, as you stated them, and invites them to see it.",
    sources: ["Job boards", "Funding news", "Google Maps", "Your own list (CSV)"],
    plan: { label: PLAN_LABEL, rows: [
      ["Business", "A coworking and managed office space in Bengaluru"],
      ["Buyers", "Startups, growing software teams, companies opening a Bengaluru office"],
      ["Markets", "India (Bengaluru)"],
      ["Searches", "Job boards: roles posted in Bengaluru; Google Maps: \"software company\", \"startup\"; funding news"],
      ["Write to", "Founder, Admin Head, HR Head"],
      ["Good fit", "Small and mid-size teams that are hiring"],
      ["Not a fit", "Companies with their own campus, other coworking operators"],
      ["Signs of need now", "Hiring in the city; funding news; a new office mentioned"],
      ["First email", "Location, private cabins and flexible terms you offer"],
      ["Goal", "A site visit"],
    ] },
    goal: "A site visit, booked on your booking page or your own booking link.",
    inbound: "Enquiries from your website, listing forms sent through Zapier or Make, or email get an answer within minutes that offers a visit.",
    limits: ["Commercial space only. Home buyers and tenants are consumers: they get the inbound agent, never cold email.", COMMON_LIMITS.facts],
    example: {
      to: "Founder, a software startup hiring in Bengaluru",
      subject: "Space for your Bengaluru team",
      body: "Hi Kavya,\n\nI saw you're hiring several people in Bengaluru. We run a managed office in Koramangala with private cabins and monthly terms, so a growing team can move in and add desks as it hires.\n\nWould you like to see it this week?",
      reply: "We need space for 12 from February. Can we visit Thursday?",
    },
    faq: [
      ["Can it find people looking for a home?", "No. People buying or renting a home are consumers, and AdxLead doesn't cold email consumers. Their enquiries can still come in through the inbound agent."],
      ["Does it list my property on portals?", "No. It finds companies and writes to them, and answers enquiries that reach your forms or inbox."],
    ],
  },
  {
    slug: "education-training", menu: "Education and training",
    title: "Find companies for your corporate training and courses",
    headline: "Find companies whose teams need the training you run, and answer student enquiries fast.",
    intro: "For corporate training, certification and skills companies, AdxLead finds employers who need what you teach, for example companies hiring many new staff in one role, and writes to HR or the learning head. Student and parent enquiries are answered by the inbound agent.",
    buyers: "Corporate trainers, soft-skills and language trainers, certification providers, training institutes that sell to employers.",
    signals: ["Job posts for many roles of one kind (support, sales, nurses, drivers)", "Company type and size words from Google Maps and their website", "A training or careers page on their site", "Funding news or a new branch"],
    angle: "The first email names the programme that fits what they are hiring for, and its format (online or on site), as you described it.",
    sources: ["Job boards", "Google Maps", "Funding news", "Your own list (CSV)"],
    plan: { label: PLAN_LABEL, rows: [
      ["Business", "A spoken English and customer service training company"],
      ["Buyers", "Call centres, IT services firms, hospitals, hotel groups"],
      ["Markets", "India (Hyderabad, Chennai, Noida)"],
      ["Searches", "Job boards: \"customer support executive\", \"voice process\"; Google Maps: \"call center\", \"hospital\""],
      ["Write to", "HR Head, Learning and Development Manager"],
      ["Good fit", "Hiring many people for customer-facing roles"],
      ["Not a fit", "Other training companies, very small offices"],
      ["Signs of need now", "Several open roles of the same kind"],
      ["First email", "The programme, batch format and on-site option you offer"],
      ["Goal", "A demo session or a consultation"],
    ] },
    goal: "A demo session or a consultation for companies; an admission or a call back for students.",
    inbound: "Students and parents who fill in your form or email you get a quick answer from your facts, moved toward an admission or a call back.",
    limits: ["Students and parents are consumers: inbound only, never cold email.", COMMON_LIMITS.facts, "Results, pass rates and placements are only mentioned if you state them as facts."],
    example: {
      to: "HR Head, a call centre hiring voice process staff",
      subject: "Training for your new voice process hires",
      body: "Hi Ravi,\n\nI saw you're hiring for several voice process roles. We run spoken English and customer service training for new hires, on site or online, in small batches.\n\nCould I show you the programme in a short session?",
      reply: "Send details. We have a batch joining next month.",
    },
    faq: [
      ["Can it email students?", "No. Students and parents are consumers, so AdxLead only answers them when they contact you first."],
      ["Can it book demo sessions?", "Yes. Interested companies get your booking page or your own booking link, with reminders before the session."],
    ],
  },
  {
    slug: "healthcare-suppliers", menu: "Healthcare suppliers",
    title: "Find clinics, hospitals and labs for your medical supplies",
    headline: "Find the clinics, labs and pharmacies that buy your medical or dental supplies.",
    intro: "For medical, dental and lab suppliers, AdxLead searches Google Maps for the kinds of clinic you supply in each city (in the local language too), checks their websites for the services that use your products, and writes to the owner or purchase manager.",
    buyers: "Distributors and makers of medical, dental, lab and pharmacy supplies and equipment selling to businesses.",
    signals: ["Clinic type and city on Google Maps", "Services on their website that use your products", "A new branch or new service mentioned on their site", "Job posts for doctors, nurses or technicians"],
    angle: "The first email names the products and brands you carry that fit their services, and how you deliver, as you stated them.",
    sources: ["Google Maps (local language too)", "Job boards", "Your own list (CSV)"],
    plan: { label: PLAN_LABEL, rows: [
      ["Business", "A dental supplies distributor serving the UAE and Saudi Arabia"],
      ["Buyers", "Dental clinics, polyclinics, dental labs"],
      ["Markets", "UAE (Dubai, Abu Dhabi), Saudi Arabia (Riyadh, Jeddah)"],
      ["Searches", "\"dental clinic\", \"dental lab\", \"polyclinic\" in each city, plus عيادة أسنان in Arabic"],
      ["Write to", "Clinic Owner, Purchase Manager, Practice Manager"],
      ["Good fit", "Their site lists implants, orthodontics or several dentists"],
      ["Not a fit", "Government hospitals (tenders), other suppliers"],
      ["Signs of need now", "A new branch; hiring dentists or assistants"],
      ["First email", "Product lines and brands you carry, delivery times you state"],
      ["Goal", "A quote request"],
    ] },
    goal: "A quote request. Prices come only from your price list; anything custom or regulatory comes to you.",
    inbound: "Clinics that reach you through your website or inbox get an answer from your facts within minutes and are moved to a quote.",
    limits: ["AdxLead doesn't check product registrations or licences. Emails make only the claims you provided.", "Government and hospital tenders are not searched.", COMMON_LIMITS.prohibited],
    example: {
      to: "Practice Manager, a dental clinic in Riyadh",
      subject: "Implant and impression supplies for your clinic",
      body: "Hi Sara,\n\nI saw your clinic offers implants and orthodontics. We distribute implant components and impression materials in Saudi Arabia, with delivery to Riyadh.\n\nWould our product list and prices be useful?",
      reply: "Yes, please include your composite range.",
    },
    faq: [
      ["Can it sell medicines?", "Prescription medicines and anything on the acceptable-use list stay blocked. Supplies and equipment sold to clinics are fine."],
      ["Who does it write to at a clinic?", "The roles in your plan, for example the owner or the purchase manager, using only addresses published on the clinic's site or listing."],
    ],
  },
  {
    slug: "logistics", menu: "Logistics and freight",
    title: "Find shippers for your freight, courier or warehousing service",
    headline: "Find the exporters, importers and online sellers that ship what you move.",
    intro: "For freight forwarders, couriers and warehouses, AdxLead finds companies that ship goods: exporters, manufacturers and ecommerce sellers in the areas you serve. It checks their websites for signs they ship, and writes to the person who books shipments.",
    buyers: "Freight forwarders, customs brokers, courier and last-mile companies, warehousing and fulfilment providers.",
    signals: ["Words on their website such as export, worldwide shipping or distributors abroad", "Company type and city on Google Maps", "Job posts for logistics or export roles", "An online shop on their site"],
    angle: "The first email names the lanes and services you offer (sea, air, customs clearance, storage) as you stated them, and asks about their next shipment.",
    sources: ["Google Maps", "Job boards", "Your own list (CSV)"],
    plan: { label: PLAN_LABEL, rows: [
      ["Business", "A freight forwarder in Chennai"],
      ["Buyers", "Garment exporters, engineering exporters, manufacturers that ship abroad"],
      ["Markets", "India (Chennai, Coimbatore, Tiruppur)"],
      ["Searches", "\"garment exporter\", \"engineering exporter\", \"manufacturer\" in each city"],
      ["Write to", "Owner, Logistics Manager, Exports Manager"],
      ["Good fit", "Their site mentions export, buyers abroad or certifications"],
      ["Not a fit", "Other forwarders, courier franchises"],
      ["Signs of need now", "Hiring a logistics or export executive; new markets on their site"],
      ["First email", "Lanes and services you listed"],
      ["Goal", "A quote for their next shipment"],
    ] },
    goal: "A quote for their next shipment. Rates come only from you; custom rates are passed to you, never answered on their own.",
    inbound: "Quote requests from your website form, ad forms or inbox get a first answer within minutes that asks for the shipment details you need.",
    limits: [COMMON_LIMITS.customs, COMMON_LIMITS.facts],
    example: {
      to: "Exports Manager, a garment exporter in Tiruppur",
      subject: "Sea freight to Europe from Chennai",
      body: "Hi Karthik,\n\nI saw you export knitwear to buyers in Europe. We handle sea and air freight from Chennai, with customs clearance at both ends.\n\nCould I quote your next shipment?",
      reply: "We ship to Hamburg every month. Send rates for a 40 ft container.",
    },
    faq: [
      ["Does it know who shipped what?", "No. Shipment and customs records come from paid data services that AdxLead doesn't include. It finds shippers from their own websites and listings."],
      ["Can it quote rates?", "Only from a price list you add. Custom rates always come to you."],
    ],
  },
];

export type Guide = { slug: string; title: string; summary: string; minutes: number; body: string };

// Help centre guides. Body is simple markdown-ish text rendered by the guide page (## headings, - lists, 1. steps).
export const GUIDES: Guide[] = [
  {
    slug: "connect-a-mailbox", title: "Connect a mailbox for cold emails", minutes: 5,
    summary: "Add a Google Workspace or Zoho mailbox so AdxLead can send from your address.",
    body: `Cold emails go from your own mailbox, so replies land where you already work.

## Before you start
- Use an address on a separate sending domain (for example try-yourbrand.com), not your main domain. If something goes wrong with cold email, your main domain stays safe.
- Google Workspace and Zoho Mail both work. Free Gmail addresses are held to 10 cold emails a day.

## Steps
1. In Google: turn on 2-step verification, then create an app password (Google Account, Security, App passwords).
2. In AdxLead open Mailboxes and press Add cold mailbox.
3. Enter the address as Login and paste the app password. SMTP server: smtp.gmail.com (Zoho: smtp.zoho.com), port 587.
4. Press Add mailbox, then Test sign-in.
5. Press Check DNS. Fix anything it marks red before sending (see the DNS guide).

## How much it sends
A new mailbox starts low and grows over a few weeks (warm-up), up to about 30 to 50 cold emails a day. Add more mailboxes to send more.`,
  },
  {
    slug: "spf-dkim-dmarc", title: "Set up SPF, DKIM and DMARC", minutes: 10,
    summary: "Three DNS records that tell Gmail and Outlook your emails are really from you.",
    body: `Without these records, many of your emails land in spam. AdxLead checks them every day and holds a mailbox to 10 cold emails a day until SPF and DMARC pass.

## SPF
Add one TXT record on the sending domain:
- Google Workspace: \`v=spf1 include:_spf.google.com ~all\`
- Zoho: \`v=spf1 include:zoho.com ~all\`
Only one SPF record per domain. If one exists, add the include to it.

## DKIM
1. Google Admin: Apps, Google Workspace, Gmail, Authenticate email. Generate a key and copy the TXT record it shows.
2. Add it at your domain provider, then press Start authentication in Google.
Zoho has the same step under Mail Admin, Domains, Email configuration.

## DMARC
Add a TXT record named \`_dmarc\` with: \`v=DMARC1; p=none; rua=mailto:you@yourdomain.com\`
Start with p=none. After a few weeks with no problems you can move to p=quarantine.

## Check it
In AdxLead, Mailboxes, press Check DNS on the mailbox. Changes can take up to a few hours to show.`,
  },
  {
    slug: "link-domain", title: "Use your own domain for links", minutes: 10,
    summary: "Unsubscribe, report, proposal and payment links in your emails open on your own domain.",
    body: `Links in your emails should use your own domain, so the email and its links match.

## Steps
1. Pick a sub-name on your sending domain, for example link.try-yourbrand.com.
2. At your domain provider add an A record: name \`link\`, value: the server IP shown in Settings, Integrations, Website.
3. Wait 15 to 30 minutes, then press Check again in that box. It says when the domain points to AdxLead.
4. Put the full address, for example https://link.try-yourbrand.com, in Public address and save.

Only the public pages your leads need open on that domain: unsubscribe, report, proposal and payment. Your dashboard never does.`,
  },
  {
    slug: "first-campaign", title: "Create your first campaign", minutes: 10,
    summary: "Tell AdxLead what you sell and who buys it. It drafts the rest from your website.",
    body: `A campaign is one offer to one kind of buyer: who to look for, what to say, which mailboxes to send from.

## Steps
1. Open Campaigns and press New campaign.
2. Enter your website. AdxLead reads it and drafts who buys from you, the signals to look for and the email angle. Change anything that's wrong.
3. Check the targets: business types and cities for Google Maps, search terms and countries for job boards.
4. Pick the mailboxes for cold emails and the email that answers hot leads.
5. Add your prices if you want proposals with payment links.
6. Start the campaign. Until you turn autopilot on, every email waits for your approval.

## Tips
- Start with one narrow buyer. "Dental clinics in Austin" works better than "small businesses".
- Read the first emails before they go. You can edit, skip or approve each one.`,
  },
  {
    slug: "sales-plan", title: "Set up your sales plan", minutes: 10,
    summary: "Describe your business in your own words. AdxLead drafts who buys from you and how to reach them; you correct and approve it.",
    body: `The sales plan is how AdxLead works for any business, not only agencies. It says who your buyers are, where to find them, who to write to, how to tell a good buyer from their website, what the first email talks about and what you want them to do next. Only an approved plan is used.

## Steps
1. Open Campaigns, create a campaign or open one, and go to its Sales plan.
2. Enter your website and describe your business in your own words: what you sell, who usually buys it, where you can deliver.
3. Press Understand my business. AdxLead reads your website and drafts the plan. If something is unclear it asks a few questions; answer them in plain words.
4. Read each part. To correct something press Change details: buyer types, countries and cities, the searches (including searches in the local language), who to email, fit words, not-a-fit rules, signs of need, the first email's topic and the goal.
5. Check the facts list. Emails may only state these facts, so add what a buyer needs (products, capacity, delivery, certificates) and remove anything that isn't true.
6. Press Looks right, use this plan (or Save and approve after editing). Finding, checking, writing and replying now follow the plan. Change it any time and approve it again.

## Suggestions
After about 20 leads of a buyer type or country have been emailed, AdxLead can see which ones reply and suggests changes, for example adding a buyer type or dropping a country. Nothing changes until you accept it.

## What it doesn't do
- No customs import or export shipment data. Those are paid services; if you have such a list, import it as a CSV.
- No cold email to consumers. If you sell to people rather than businesses, use the inbound agent: your website and ad forms, and email enquiries.
- Prohibited offers (see Acceptable use) stay blocked, whatever the plan says.

## Tips
- Start narrow: one product, two or three buyer types, a few cities.
- Read the first emails before they go. New campaigns start in approval mode.`,
  },
  {
    slug: "mailchimp-brevo", title: "Connect Mailchimp or Brevo", minutes: 5,
    summary: "Add clients and people who said yes to your newsletter list automatically.",
    body: `AdxLead doesn't send newsletters. It adds the right people to your own Mailchimp or Brevo list, and you send from there.

## Steps
1. Open Settings, Bulk email.
2. Pick Mailchimp or Brevo and paste an API key (the page shows where to find it).
3. Load your lists and pick one.
4. Turn on Add new clients automatically, or add leads who agreed one by one from their page.

## Who can be added
Only leads who replied to you or paid. Leads that were only found and emailed can never be added. Anyone who unsubscribes from your emails is unsubscribed from the list too.`,
  },
  {
    slug: "sending-limits", title: "Why there are sending limits", minutes: 4,
    summary: "How warm-up and daily sending limits protect a new mailbox, keep cold emails out of spam and decide how many you can send.",
    body: `Gmail and Outlook watch how many emails a new address sends to strangers. Too many too fast and everything goes to spam, and the domain can be blocked.

## What AdxLead does
- A new mailbox starts with a few emails a day and grows over two to four weeks.
- Each mailbox has a daily limit, usually 30 to 50 cold emails.
- Emails go out on weekdays in the prospect's morning, one by one.
- If more than 5% of emails bounce, that mailbox pauses and you get an alert.

## Sending more
Add more mailboxes. Ten mailboxes at 40 a day is 400 cold emails a day, each one sent at a safe pace.`,
  },
];

export const FEATURES = [
  { id: "find", title: "Find leads", text: "Searches Google Maps, job boards, hiring threads and funding news for the buyers you describe. Every company is saved once, so the same business is never found twice.", points: ["Google Maps by business type and city", "Job boards by role and country", "Funding news and hiring threads", "Import your own CSV"] },
  { id: "audit", title: "Check each one", text: "Opens each website and records what it finds: speed on a phone, HTTPS, booking, chat, analytics. For developer services it reads the job post instead and notes the role and tech stack.", points: ["A short report the lead can open", "Contact email found on their own site", "Mail check on the domain before sending", "Fit and decision-maker worked out"] },
  { id: "write", title: "Write the emails", text: "Writes a first email and follow-ups built on what it found. A second AI checks every email for made-up numbers, foreign links and banned phrases before it can go.", points: ["Four emails, then a gentle nurture", "Your banned phrases are never used", "Weak drafts are rewritten or held for you", "Your first emails wait for your approval"] },
  { id: "send", title: "Send safely", text: "Sends from your own mailboxes, one by one, in the prospect's morning on weekdays. New mailboxes warm up slowly and pause themselves if too many emails bounce.", points: ["Several mailboxes, each with its own limit", "SPF, DKIM and DMARC checked daily", "Unsubscribe link and postal address in every email", "Links on your own domain"] },
  { id: "reply", title: "Handle replies", text: "Reads every reply and sorts it: interested, question, later, not interested, unsubscribe. Simple questions get an answer from your facts; anything sensitive comes to you.", points: ["Replies come from your hot leads email", "Contracts, refunds and prices always go to you", "Later means a reminder, not a lost lead", "Unsubscribes stop every campaign for that person"] },
  { id: "close", title: "Send proposals and get paid", text: "Builds a proposal from your price list with every discount shown, adds a payment link, and follows up. When it's paid, the deal is marked won.", points: ["Razorpay, Stripe, a payment link or bank transfer", "Monthly and yearly subscriptions", "You press Send on every proposal", "Clients can join your Mailchimp or Brevo list"] },
];

/** The inbound agent: people who contact the business first (website forms, ad forms, email inquiries). */
export const INBOUND_FEATURES = [
  { id: "capture", title: "Catch every inbound lead", text: "Each campaign gets a capture link for your website form, plus connections for Zapier, Make or n8n, Google Ads lead forms, a Google Sheet and HubSpot forms. Point an inbox at a campaign and new senders become leads too.", points: ["Website forms and ad lead forms", "Incoming email inquiries", "Form answers, UTM tags and ad name kept with the lead", "Duplicates and vendor pitches ignored"] },
  { id: "qualify", title: "Reply and qualify in minutes", text: "AdxLead reads what the person asked, scores how well they fit, and writes a first answer from your own facts that moves them to the next step: a price, a call, a visit or a booking.", points: ["Answered in minutes, not days", "The first 10 replies of a campaign wait for your approval", "Fake and suspicious form entries held, not answered", "A fit score on every lead"] },
  { id: "follow", title: "Answer questions and objections", text: "Questions about price, timing or scope get an answer from what you've written down. Anything about contracts, NDAs, refunds or custom prices comes to you with a note, never an automatic reply.", points: ["Every reply answered in the same thread", "Your booking page or your own booking link", "Sensitive questions always go to you", "Your rules for what it may say"] },
  { id: "inbound-close", title: "Proposal and payment link", text: "When a request clearly matches one item on your price list, the proposal is drafted for you to send. Turn on Direct proposal and it goes out at list price without waiting.", points: ["Built from your own price list", "Stripe, Razorpay, a payment link or bank transfer", "Follow-ups until it's paid", "Won when the payment arrives"] },
];

const PRICED = generated.plans.filter((p) => p.price_usd > 0);
const FROM_USD = Math.min(...PRICED.map((p) => p.price_usd));
const FROM_INR = Math.min(...PRICED.map((p) => p.price_inr || Infinity));

export const FAQ: [string, string][] = [
  ["What is AdxLead?", "AdxLead is an AI sales agent for businesses that sell to other businesses: agencies, service firms, exporters, manufacturers, distributors and more. Its outbound agent finds businesses that need what you sell and emails them from your own mailbox. Its inbound agent answers people who contact you through your website or email. Both follow up, sort replies and send your proposal with a payment link."],
  ["What is the best affordable AI sales agent for outbound and inbound leads?", `That depends on your volume and budget. AdxLead is built for agencies and small B2B teams: one monthly plan from $${FROM_USD} (₹${FROM_INR.toLocaleString("en-IN")} in India) covers finding leads, cold email, inbound replies, proposals and payment links, with approval mode on by default. Enterprise AI SDRs usually sell yearly contracts in the thousands of dollars a month.`],
  ["How much does AdxLead cost?", `Plans start at $${FROM_USD} a month (₹${FROM_INR.toLocaleString("en-IN")} in India), with AI included in every plan. Dollars are paid with Stripe, rupees with Razorpay. See the pricing page for what each plan includes.`],
  ["How fast does it answer inbound leads?", "A website or ad form lead is usually answered within minutes. While a campaign is new, its first 10 replies wait for you to approve them, so the first answers go out when you press Send."],
  ["Will it email people without asking me?", "Not until you allow it. New campaigns start in approval mode: every email waits for you to approve, edit or skip it. You can turn on autopilot when you trust what it writes, and pause everything with one switch."],
  ["Which address do the emails come from?", "Your own mailboxes. You connect them once, and replies land in your inbox as well as in AdxLead."],
  ["Where do the leads and emails come from?", "Public sources: Google Maps, job boards, hiring threads, funding news and the company's own website, plus any list you import. Email addresses are never guessed."],
  ["Does it work for my kind of business?", "If you sell to businesses, very likely. Add your website and describe your business in your own words: AdxLead drafts a sales plan with your buyers, where to find them, who to write to and what to say first. You correct and approve it before anything is found or sent. It doesn't cold email consumers, and it has no customs import or export data."],
  ["Do I need AI keys or technical skills?", "No. AI is included in every plan. You need a mailbox and access to your domain's DNS settings, and the help guides walk through both."],
  ["Is there a free trial?", "Yes. Sign up with your business email and confirm it: your 14-day trial starts at once, with no credit card. It includes up to 100 leads, 100 cold emails in total, and your first 30 emails written and sent for you. After that you approve each email until you choose a plan."],
  ["Is this legal?", "AdxLead is built for B2B outreach with an unsubscribe link and your postal address in every email, and it stops when someone opts out. Rules differ by country, so check what applies to you."],
];
