// CookieYes (current markup, from memory): banner + preference modal. Variant via <body data-v>.
(function(){
  const v = document.body.dataset.v || 'full';
  const has = /cookieyes-consent=[^;]*action:yes/.test(document.cookie);
  const css = document.createElement('style');
  css.textContent = `.cky-hide{display:none!important}
  .cky-consent-container{position:fixed;z-index:9999}
  .cky-banner-bottom{bottom:0;left:0;right:0}
  .cky-box-bottom-left{bottom:40px;left:40px;width:440px}
  .cky-popup-center{top:50%;left:50%;transform:translate(-50%,-50%);width:500px}
  .cky-consent-bar{background:#fff;border:1px solid #f4f4f4;padding:20px;box-shadow:0 -1px 10px rgba(0,0,0,.2)}
  .cky-btn{padding:8px 27px;margin:4px;border:2px solid #1863dc;background:#fff;color:#1863dc;cursor:pointer}
  .cky-btn-accept{background:#1863dc;color:#fff}
  .cky-overlay{position:fixed;inset:0;background:#000;opacity:.4;z-index:9998}
  .cky-modal{position:fixed;top:50%;left:50%;transform:translate(-50%,-50%);width:600px;background:#fff;z-index:10000;opacity:0;visibility:hidden;padding:20px}
  .cky-modal.cky-modal-open{opacity:1;visibility:visible}
  .cky-btn-revisit-wrapper{position:fixed;left:15px;bottom:15px;width:45px;height:45px;border-radius:50%;background:#0056a7}`;
  document.head.appendChild(css);
  const layout = v === 'box' ? 'cky-box-bottom-left' : v === 'popup' ? 'cky-popup-center' : 'cky-banner-bottom';
  const rejectFirst = v === 'l2' ? '' : '<button class="cky-btn cky-btn-reject" aria-label="Reject All">Reject All</button>';
  const html = `
  ${v === 'popup' ? '<div class="cky-overlay cky-hide"></div>' : ''}
  <div class="cky-consent-container ${layout} cky-hide" tabindex="0" aria-label="We value your privacy" role="region">
    <div class="cky-consent-bar" data-cky-tag="notice" style="background-color:#FFFFFF;border-color:#f4f4f4">
      <div class="cky-notice"><p class="cky-title" role="heading" aria-level="1">We value your privacy</p>
        <div class="cky-notice-group"><div class="cky-notice-des" data-cky-tag="description"><p>We use cookies to enhance your browsing experience, serve personalised ads or content, and analyse our traffic. By clicking "Accept All", you consent to our use of cookies.</p></div>
          <div class="cky-notice-btn-wrapper" data-cky-tag="notice-buttons">
            <button class="cky-btn cky-btn-customize" aria-label="Customise" data-cky-tag="settings-button">Customise</button>
            ${rejectFirst}
            <button class="cky-btn cky-btn-accept" aria-label="Accept All" data-cky-tag="accept-button">Accept All</button>
          </div></div></div></div></div>
  <div class="cky-modal" tabindex="0" data-cky-tag="detail">
    <div class="cky-preference-center"><div class="cky-preference-header"><span class="cky-preference-title">Customise Consent Preferences</span>
    <button class="cky-btn-close" aria-label="Close">x</button></div>
    <div class="cky-preference-body-wrapper"><p>We use cookies to help you navigate efficiently. Necessary cookies are always active.</p>
      <div class="cky-accordion"><div class="cky-accordion-item"><div class="cky-accordion-header"><button class="cky-accordion-btn">Analytics</button>
      <div class="cky-switch"><input type="checkbox" id="ckySwitchanalytics"></div></div></div></div></div>
    <div class="cky-footer-wrapper"><div class="cky-prefrence-btn-wrapper">
      <button class="cky-btn cky-btn-reject" aria-label="Reject All">Reject All</button>
      <button class="cky-btn cky-btn-preferences" aria-label="Save My Preferences">Save My Preferences</button>
      <button class="cky-btn cky-btn-accept" aria-label="Accept All">Accept All</button>
    </div></div></div></div>
  <div class="cky-btn-revisit-wrapper cky-revisit-bottom-left cky-hide" data-tooltip="Consent Preferences"><button class="cky-btn-revisit" aria-label="Consent Preferences"></button></div>`;
  const root = document.createElement('div'); root.innerHTML = html; document.body.appendChild(root);
  window.getCkyConsent = () => ({});
  const banner = root.querySelector('.cky-consent-container'), modal = root.querySelector('.cky-modal');
  const overlay = root.querySelector('.cky-overlay'), revisit = root.querySelector('.cky-btn-revisit-wrapper');
  const close = () => { banner.classList.add('cky-hide'); overlay && overlay.classList.add('cky-hide'); modal.classList.remove('cky-modal-open'); revisit.classList.remove('cky-hide'); };
  const store = (a) => { document.cookie = 'cookieyes-consent=consentid:x,consent:' + (a ? 'yes' : 'no') + ',action:yes,analytics:' + (a ? 'yes' : 'no') + ',advertisement:' + (a ? 'yes' : 'no') + '; path=/; max-age=31536000'; close(); };
  root.querySelectorAll('.cky-btn-accept').forEach(b => b.addEventListener('click', () => store(true)));
  root.querySelectorAll('.cky-btn-reject').forEach(b => b.addEventListener('click', () => store(false)));
  root.querySelector('.cky-btn-preferences').addEventListener('click', () => store(document.getElementById('ckySwitchanalytics').checked));
  root.querySelector('.cky-btn-customize').addEventListener('click', () => { modal.classList.add('cky-modal-open'); });
  if (has) { revisit.classList.remove('cky-hide'); }
  else setTimeout(() => { banner.classList.remove('cky-hide'); overlay && overlay.classList.remove('cky-hide'); }, 400);
})();
