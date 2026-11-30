import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { runInNewContext } from 'node:vm';

const script = readFileSync(new URL('./offplan-german-withdrawal.js', import.meta.url), 'utf8');
const origin = 'https://blackswanrealestate.ae';
const path = '/off-plan-dubai-de-de/';
const endpoint = origin + '/wp-json/bsre/v1/offplan-country' + path + 'ad-withdraw';
const csrf = 'cc1|1234567890|' + 'a'.repeat(64);
const pendingCookie = '__Host-bsre_de_offplan_ads_pending';
const channelName = 'bsre-de-offplan-ads-choice';
const marker = '17ced6005bf846189ecf3545052b4017';
const cookieOptions = '; Path=/; Secure; SameSite=Strict';
const confirmed = { ok: true, measurement_eligible: false };

function render({ pathname = path, data = { endpoint, csrf }, channelAvailable = true, respond } = {}) {
  const actions = [];
  const calls = [];
  const jar = new Map();
  const status = { textContent: '' };
  let clickListener;
  let timeout;
  const button = {
    disabled: false,
    addEventListener(event, listener) { assert.equal(event, 'click'); clickListener = listener; }
  };
  const panel = {
    dataset: data,
    querySelector(selector) { return { button, 'p[role="status"]': status }[selector]; }
  };
  const document = {
    getElementById(id) { return id === 'bsre-german-withdrawal' ? panel : null; },
    get cookie() { return Array.from(jar, entry => entry.join('=')).join('; '); },
    set cookie(value) {
      const [pair, maxAge] = value.split(';');
      const [name, raw] = pair.split('=');
      actions.push(['cookie', value]);
      if (maxAge === ' Max-Age=0') jar.delete(name);
      else jar.set(name, raw);
    }
  };

  runInNewContext(script, {
    location: { origin, pathname }, document, AbortController,
    crypto: { randomUUID: () => '17ced600-5bf8-4618-9ecf-3545052b4017' },
    BroadcastChannel: class {
      constructor(name) {
        if (!channelAvailable) throw new Error('Channel unavailable');
        assert.equal(name, channelName);
      }
      postMessage(value) { actions.push(['channel', value]); }
      close() {}
    },
    localStorage: {
      setItem(key, value) { actions.push(['set', key, value]); },
      removeItem(key) { actions.push(['remove', key]); }
    },
    fetch: async (url, options) => {
      actions.push(['POST', url]);
      calls.push({ url, ...options });
      return respond ? respond(options) : { ok: true, json: async () => confirmed };
    },
    setTimeout(callback, delay) { assert.equal(delay, 10000); timeout = callback; return 1; },
    clearTimeout(timer) { assert.equal(timer, 1); timeout = undefined; }
  });

  return { actions, button, calls, document, status, jar, expire: () => timeout(),
    hasControl: () => Boolean(clickListener), click: (isTrusted = true) => clickListener?.({ isTrusted }) };
}

test('only the exact German route, endpoint and CSRF shape register a control', () => {
  assert.equal(render().hasControl(), true);
  assert.equal(render({ pathname: '/off-plan-dubai-en-de/' }).hasControl(), false);
  for (const invalid of [endpoint.replace('https:', 'http:'), endpoint + '?q=1', endpoint + '#fragment',
    endpoint.replace('blackswanrealestate.ae', 'other.invalid'), endpoint.replace('ad-withdraw', 'ad-choice')]) {
    assert.equal(render({ data: { endpoint: invalid, csrf } }).hasControl(), false);
  }
  assert.equal(render({ data: { endpoint, csrf: 'other-scope-token' } }).hasControl(), false);
});

test('a trusted click denies first, sends exactly one bounded withdrawal and clears only after acknowledgement', async () => {
  const page = render();
  assert.deepEqual(page.actions, []);
  await page.click(false);
  assert.deepEqual(page.actions, []);

  const saving = page.click();
  assert.equal(page.button.disabled, true);
  await page.click();
  assert.deepEqual(page.actions, [
    ['cookie', pendingCookie + '=' + marker + '; Max-Age=15552000' + cookieOptions],
    ['channel', 'invalidate'],
    ['POST', endpoint]
  ]);
  const [request] = page.calls;
  assert.equal(request.method, 'POST');
  assert.equal(request.credentials, 'same-origin');
  assert.equal(request.cache, 'no-store');
  assert.equal(request.redirect, 'error');
  assert.equal(request.referrerPolicy, 'no-referrer');
  assert.equal(request.headers['Content-Type'], 'application/json');
  assert.equal(request.headers['X-BSRE-CSRF'], csrf);
  assert.equal(request.body, '{}');

  await saving;
  assert.deepEqual(page.actions.at(-1), ['cookie', pendingCookie + '=; Max-Age=0' + cookieOptions]);
  assert.equal(page.jar.has(pendingCookie), false);
  assert.equal(page.status.textContent, 'Die Anzeigenmessung wurde widerrufen.');
  assert.equal(page.button.disabled, false);
});

test('the storage event carries the same cross-tab denial when BroadcastChannel is unavailable', async () => {
  const page = render({ channelAvailable: false });
  await page.click();
  assert.deepEqual(page.actions.slice(1, 4), [
    ['set', channelName + '-invalidate', 'invalidate'],
    ['remove', channelName + '-invalidate'],
    ['POST', endpoint]
  ]);
});

test('network failure, bad JSON, rejected status or an inexact acknowledgement retain the marker', async () => {
  for (const respond of [
    () => { throw new Error('Offline'); },
    () => ({ ok: true, json: async () => { throw new SyntaxError('Bad JSON'); } }),
    () => ({ ok: false, json: async () => confirmed }),
    () => ({ ok: true, json: async () => ({ ok: true, measurement_eligible: true }) }),
    () => ({ ok: true, json: async () => ({ ...confirmed, extra: true }) })
  ]) {
    const page = render({ respond });
    await page.click();
    assert.equal(page.jar.get(pendingCookie), marker);
    assert.match(page.status.textContent, /nicht bestätigt/);
    assert.equal(page.button.disabled, false);
  }
});

test('the timeout aborts the request and retains the marker', async () => {
  const page = render({ respond: ({ signal }) => new Promise((_, reject) => {
    signal.addEventListener('abort', () => reject(signal.reason), { once: true });
  }) });
  const saving = page.click();
  page.expire();
  await saving;
  assert.equal(page.calls[0].signal.aborted, true);
  assert.equal(page.jar.get(pendingCookie), marker);
  assert.match(page.status.textContent, /nicht bestätigt/);
});

test('an acknowledged request preserves a newer tab’s pending marker', async () => {
  const page = render();
  const saving = page.click();
  page.document.cookie = pendingCookie + '=' + 'e'.repeat(32) + '; Max-Age=15552000' + cookieOptions;
  await saving;
  assert.equal(page.jar.get(pendingCookie), 'e'.repeat(32));
  assert.equal(page.status.textContent, 'Die Anzeigenmessung wurde widerrufen.');
});
