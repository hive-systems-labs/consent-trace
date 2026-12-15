window.miniCky = function (cfg) {
  cfg = cfg || {};
  const stored = cfg.storage === 'local' ? localStorage.getItem('cky') : (document.cookie.match(/cky=([^;]+)/) || [])[1];
  const d = document.createElement('div');
  d.className = 'cky-consent-container cky-banner-bottom';
  d.style.cssText = 'position:fixed;bottom:0;left:0;right:0;background:#fff;padding:20px;box-shadow:0 0 10px #0005;z-index:999;font:14px sans-serif';
  d.innerHTML = '<div class="cky-consent-bar"><p>We use cookies to enhance your browsing experience and analyse our traffic.</p>'
    + '<button class="cky-btn cky-btn-reject" style="width:160px;height:40px">Reject All</button> '
    + '<button class="cky-btn cky-btn-accept" style="width:160px;height:40px">Accept All</button></div>';
  window.getCkyConsent = () => ({});
  const save = (c) => {
    if (cfg.storage === 'local') localStorage.setItem('cky', c);
    else document.cookie = 'cky=' + c + '; max-age=86400; path=' + (cfg.path || '/');
    d.remove();
    if (cfg.after) cfg.after(c);
  };
  const ev = cfg.event || 'click';
  d.querySelector('.cky-btn-accept').addEventListener(ev, () => save('accept'));
  d.querySelector('.cky-btn-reject').addEventListener(ev, () => { if (cfg.onReject) cfg.onReject(save); else save('reject'); });
  if (stored) { if (cfg.returnAfter) setTimeout(() => document.body.appendChild(d), cfg.returnAfter); return d; }
  setTimeout(() => document.body.appendChild(d), cfg.delay || 300);
  return d;
};
