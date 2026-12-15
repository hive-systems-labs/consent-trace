// Host side of an iframe CMP: fixed iframe at the bottom, first-party cookie set from postMessage.
window.xoCmp = function (mode, opts) {
  opts = opts || {};
  const make = () => {
    const f = document.createElement('iframe');
    f.id = 'sp_message_iframe_1';
    f.src = 'http://localhost:' + location.port + '/xo_inner.html?mode=' + mode;
    f.style.cssText = 'position:fixed;left:0;right:0;bottom:0;width:100%;height:130px;border:0;z-index:100;box-shadow:0 0 10px #0006';
    document.body.appendChild(f); return f;
  };
  if (/xo=/.test(document.cookie)) return;
  let f = null;
  setTimeout(() => { f = make(); }, opts.delay || 300);
  window.addEventListener('message', (e) => {
    if (typeof e.data !== 'string' || !e.data.startsWith('cmp:')) return;
    if (opts.replace) { f.remove(); f = make(); return; }   // choice not taken: a fresh message iframe
    document.cookie = 'xo=' + e.data.slice(4) + '; path=/; max-age=86400';
    f.remove();
  });
};
