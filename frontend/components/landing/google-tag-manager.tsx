/** Google Tag Manager, on the public landing page only. Never inside the app: lead data stays out of Google.
 *  Links from the landing page into the app are full page loads, so GTM is not carried into the dashboard. */
export const GTM_ID = "GTM-WGBP4KCH";

const BOOT = `window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}
dataLayer.push({'gtm.start':new Date().getTime(),event:'gtm.js'});gtag('js',new Date());
(function(){var s=document.createElement('script');s.async=true;s.src='https://www.googletagmanager.com/gtm.js?id=${GTM_ID}';document.head.appendChild(s);})();`;

export function GoogleTagManager() {
  return (
    <>
      <script dangerouslySetInnerHTML={{ __html: BOOT }} />
      <noscript>
        <iframe src={`https://www.googletagmanager.com/ns.html?id=${GTM_ID}`} height="0" width="0" style={{ display: "none", visibility: "hidden" }} title="Google Tag Manager" />
      </noscript>
    </>
  );
}
