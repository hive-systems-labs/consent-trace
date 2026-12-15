(function(){
  if (/own=/.test(document.cookie)) return;
  const d = document.createElement('div');
  d.id = 'own-banner'; d.setAttribute('role','dialog');
  d.style.cssText = 'position:fixed;bottom:0;left:0;right:0;background:#eee;padding:18px;z-index:50;font:15px sans-serif';
  d.innerHTML = '<p>We use cookies for analytics and advertising on this site.</p><button id="own-acc">Accept all</button> <button id="own-rej">Reject all</button>';
  document.body.appendChild(d);
  const s = (c) => { document.cookie = 'own=' + c + '; path=/; max-age=86400'; d.remove(); };
  d.querySelector('#own-acc').onclick = () => s('accept');
  d.querySelector('#own-rej').onclick = () => s('reject');
})();
