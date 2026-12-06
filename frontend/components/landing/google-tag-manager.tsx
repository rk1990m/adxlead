/** Google Tag Manager, on the public website only. Never inside the app: lead data stays out of Google.
 *  Consent: visitors in the UK, EU/EEA and Switzerland (guessed from the browser time zone) must accept first;
 *  everyone else gets it by default and can turn it off under "Cookie settings" in the footer. The choice is
 *  kept in localStorage ("adx-consent" = granted | denied). No <noscript> iframe: it would set cookies without consent. */
export const GTM_ID = "GTM-WGBP4KCH";

const BOOT = `(function(){
var c=null;try{c=localStorage.getItem('adx-consent')}catch(e){}
var tz='';try{tz=Intl.DateTimeFormat().resolvedOptions().timeZone||''}catch(e){}
var optIn=/^Europe\\//.test(tz)||/^Atlantic\\/(Reykjavik|Canary|Madeira|Azores|Faroe)$/.test(tz);
window.__adxConsent={optIn:optIn,choice:c};
window.__adxLoadGtm=function(){if(window.__adxGtm)return;window.__adxGtm=1;
window.dataLayer=window.dataLayer||[];window.dataLayer.push({'gtm.start':new Date().getTime(),event:'gtm.js'});
var s=document.createElement('script');s.async=true;s.src='https://www.googletagmanager.com/gtm.js?id=${GTM_ID}';document.head.appendChild(s);};
if(c==='granted'||(c===null&&!optIn))window.__adxLoadGtm();
})();`;

export function GoogleTagManager() {
  return <script dangerouslySetInnerHTML={{ __html: BOOT }} />;
}
