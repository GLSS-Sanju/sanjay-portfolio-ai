(function () {
  const KEY = 'sanjay_cookie_consent';
  try {
    if (localStorage.getItem(KEY)) return;
  } catch (e) {
    if (document.cookie.includes(KEY + '=')) return;
  }

  const banner = document.createElement('div');
  banner.id = 'cookie-consent-banner';
  banner.setAttribute('role', 'dialog');
  banner.setAttribute('aria-label', 'Cookie consent');
  banner.style.cssText = [
    'position:fixed', 'left:16px', 'right:16px', 'bottom:16px', 'z-index:9999',
    'max-width:560px', 'margin:0 auto', 'padding:14px 18px', 'border-radius:14px',
    'background:rgba(13,20,38,0.95)', 'color:#f1f5f9',
    'border:1px solid rgba(255,255,255,0.16)', 'backdrop-filter:blur(12px)',
    'box-shadow:0 16px 40px rgba(0,0,0,0.45)',
    'display:flex', 'align-items:center', 'justify-content:space-between',
    'gap:14px', 'flex-wrap:wrap', 'font-family:Inter,system-ui,sans-serif', 'font-size:13px'
  ].join(';');

  const msg = document.createElement('span');
  msg.style.cssText = 'flex:1;min-width:220px;line-height:1.45;color:#cbd5e1;';
  msg.textContent = 'This site uses optional cookies and basic analytics (including IP if accepted) to improve the portfolio and AI assistant. ';

  const link = document.createElement('a');
  link.href = '/privacy';
  link.textContent = 'Privacy Policy';
  link.style.cssText = 'color:#34d3ad;text-decoration:underline;';
  msg.appendChild(link);

  const btns = document.createElement('div');
  btns.style.cssText = 'display:flex;gap:8px;';

  const decline = document.createElement('button');
  decline.type = 'button';
  decline.textContent = 'Decline';
  decline.style.cssText = 'padding:8px 14px;border-radius:8px;border:1px solid rgba(255,255,255,0.2);background:transparent;color:#e2e8f0;cursor:pointer;font-weight:600;font-size:12.5px;';

  const accept = document.createElement('button');
  accept.type = 'button';
  accept.textContent = 'Accept';
  accept.style.cssText = 'padding:8px 14px;border-radius:8px;border:none;background:#16c098;color:#042f2e;cursor:pointer;font-weight:700;font-size:12.5px;';

  function finish(choice) {
    try { localStorage.setItem(KEY, choice); } catch (e) {}
    document.cookie = `${KEY}=${choice}; path=/; max-age=${60 * 60 * 24 * 180}; SameSite=Lax`;
    banner.remove();
    if (choice === 'accepted') {
      const apiFetch = typeof window.sanjayApiFetch === 'function' ? window.sanjayApiFetch : fetch;
      apiFetch('/api/consent', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          status: 'accepted',
          page: window.location.pathname || '/',
          cookies: document.cookie || `${KEY}=accepted`
        })
      }).catch(() => {});
    }
  }

  decline.addEventListener('click', () => finish('declined'));
  accept.addEventListener('click', () => finish('accepted'));

  btns.append(decline, accept);
  banner.append(msg, btns);
  document.addEventListener('DOMContentLoaded', () => document.body.appendChild(banner));
  if (document.body) document.body.appendChild(banner);
})();
