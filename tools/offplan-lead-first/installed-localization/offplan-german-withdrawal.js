/* First-party withdrawal for a previously saved German advertising choice. */
(function () {
  'use strict';
  const path = '/off-plan-dubai-de-de/';
  if (location.pathname !== path) return;

  const panel = document.getElementById('bsre-german-withdrawal');
  const button = panel?.querySelector('button');
  const status = panel?.querySelector('p[role="status"]');
  if (!button || !status) return;

  const { endpoint, csrf } = panel.dataset;
  if (endpoint !== location.origin + '/wp-json/bsre/v1/offplan-country' + path + 'ad-withdraw'
      || !/^cc1\|[1-9][0-9]{0,10}\|[a-f0-9]{64}$/.test(csrf)) return;

  const pendingCookie = '__Host-bsre_de_offplan_ads_pending';
  const channelName = 'bsre-de-offplan-ads-choice';
  const storageKey = channelName + '-invalidate';
  const cookieOptions = '; Path=/; Secure; SameSite=Strict';

  function pendingMarker() {
    const prefix = pendingCookie + '=';
    const item = document.cookie.split(';').map(value => value.trim()).find(value => value.startsWith(prefix));
    return item === undefined ? null : item.slice(prefix.length);
  }

  function markWithdrawal() {
    try {
      const marker = crypto.randomUUID().replaceAll('-', '');
      document.cookie = pendingCookie + '=' + marker + '; Max-Age=15552000' + cookieOptions;
      return pendingMarker() === marker ? marker : '';
    } catch (_) { return ''; }
  }

  function notifyPeers() {
    try {
      const channel = new BroadcastChannel(channelName);
      try { channel.postMessage('invalidate'); } finally { channel.close(); }
      return;
    } catch (_) { /* Use the existing storage event when the channel is unavailable. */ }
    try {
      localStorage.setItem(storageKey, 'invalidate');
      localStorage.removeItem(storageKey);
    } catch (_) { /* The pending cookie still carries the denial. */ }
  }

  button.addEventListener('click', async event => {
    if (!event.isTrusted || button.disabled) return;
    button.disabled = true;
    status.textContent = 'Ihr Widerruf wird gespeichert.';
    const marker = markWithdrawal();
    notifyPeers();

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 10000);
    try {
      const response = await fetch(endpoint, {
        method: 'POST', credentials: 'same-origin', cache: 'no-store', redirect: 'error',
        referrerPolicy: 'no-referrer', signal: controller.signal,
        headers: { 'Content-Type': 'application/json', 'X-BSRE-CSRF': csrf },
        body: '{}'
      });
      const result = await response.json();
      if (!response.ok || result?.ok !== true || result.measurement_eligible !== false || Object.keys(result).length !== 2) {
        throw new Error('Withdrawal was not confirmed');
      }
      try {
        if (marker && pendingMarker() === marker) document.cookie = pendingCookie + '=; Max-Age=0' + cookieOptions;
      } catch (_) { /* A retained marker keeps the browser in denial. */ }
      status.textContent = 'Die Anzeigenmessung wurde widerrufen.';
    } catch (_) {
      status.textContent = 'Ihr Widerruf konnte nicht bestätigt werden. Laden Sie die Seite neu und versuchen Sie es erneut.';
    } finally {
      clearTimeout(timer);
      button.disabled = false;
    }
  });
}());
