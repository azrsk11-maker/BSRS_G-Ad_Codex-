import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {test} from 'node:test';
import {runInNewContext} from 'node:vm';

const origin = 'https://blackswanrealestate.ae';
const canonical = '/enquire/off-plan/';
const busy = {accepted: false, code: 'RECEIVER_BUSY_RETRY_SAME_ID', retryable: true};
const uncertain = {...busy, code: 'ACCEPTANCE_UNCERTAIN_RETRY_SAME_ID'};
const accepted = {accepted: true, lead_id: 'BSRE-SYNTHETIC', event_id: 'evt_SYNTHETIC', measurement_eligible: false};
const configured = process.env.BSRE_BUSY_REVIEW_DIR;
assert.ok(configured, 'Set a review-only candidate folder for the browser tests');

const routes = [
  [canonical, 'assets/lead.js', false],
  ['/off-plan-dubai-en-in/', 'assets/en-IN/lead.js', false],
  ...[
    ['en-de', ''], ['de-de', 'de-DE'], ['en-fr', ''], ['fr-fr', 'fr-FR'],
    ['en-tw', ''], ['zh-hant-tw', 'zh-Hant-TW'], ['ar-ae', 'ar-AE'], ['hi-in', 'hi-IN'],
  ].map(([slug, locale]) => [`/off-plan-dubai-${slug}/`,
    locale ? `assets/${locale}/lead.js` : 'assets/lead.js', true]),
];
const selected = process.env.BSRE_BUSY_BASE_FIXTURE === '1' ? routes.slice(0, 1) : routes;

function page({route = selected[0], results = [busy, accepted]} = {}) {
  const [path, file, country] = route;
  const handlers = new Map();
  const windowHandlers = new Map();
  const timers = new Map();
  const requests = [];
  const button = {dataset: {}, textContent: 'Submit'};
  const status = {dataset: {}};
  const elements = {name: {value: 'Synthetic'}, contact_consent: {checked: true}};
  const form = {
    dataset: {role: 'off_plan', landingPath: canonical},
    elements: {namedItem: key => elements[key]},
    isConnected: true,
    querySelector: selector => selector === '[data-bsre-status]' ? status : button,
    reportValidity: () => true,
    addEventListener: (name, fn) => handlers.set(name, fn),
  };
  let clock = 1800000000000;
  let nextTimer = 0;
  let consent = null;
  const document = {
    readyState: 'complete', visibilityState: 'visible', referrer: '',
    querySelector: () => form,
    querySelectorAll: selector => selector === 'form[data-bsre-form]' ? [form] : [],
  };
  const window = {
    location: new URL(origin + path),
    crypto: {randomUUID: () => '00000000-0000-4000-8000-000000000001'},
    BSRELeadConfig: {endpoint: origin + '/wp-json/bsre/v1/lead', measurementEligible: false},
    BSREConsentBridge: {
      permissions: () => ({analytics: false, advertising: false}),
      getSnapshot: () => consent,
    },
    BSREWordPress: country ? {countryOffplanPath: path} : {},
    setTimeout(fn, ms) { timers.set(++nextTimer, {fn, ms}); return nextTimer; },
    clearTimeout: key => timers.delete(key),
    addEventListener: (name, fn) => windowHandlers.set(name, fn),
    dispatchEvent() {},
    CustomEvent: class {},
    async fetch(url, body) {
      assert.equal(url, window.BSRELeadConfig.endpoint);
      requests.push(body);
      const result = results[requests.length - 1];
      assert.ok(result, 'Unexpected mocked fetch');
      if (result instanceof Error) throw result;
      const code = result.httpStatus ?? (result.accepted ? 200 : 503);
      return {ok: code >= 200 && code < 300, status: code, json: async () => result};
    },
  };
  const MockDate = class extends Date {
    constructor(...args) { super(...(args.length ? args : [clock])); }
    static now() { return clock; }
  };
  const source = readFileSync(join(configured, file), 'utf8');
  runInNewContext(source, {window, document, URL, AbortController, Date: MockDate});
  const submit = () => handlers.get('submit')({preventDefault() {}});
  return {
    window, document, form, elements, requests, status, button, submit,
    edit: () => handlers.get('input')({target: null}),
    pagehide: () => windowHandlers.get('pagehide')(),
    setConsent: value => { consent = value; },
    nextDelay: () => [...timers].find(([, timer]) => timer.ms === 1200),
    advance(ms = 1200) {
      const [key, timer] = this.nextDelay();
      clock += ms;
      timers.delete(key);
      timer.fn();
    },
  };
}

const settle = () => new Promise(resolve => setImmediate(resolve));

for (const route of selected) {
  test(`${route[0]} retries one explicit BUSY with the original UUID and bytes`, async () => {
    const f = page({route});
    const completion = f.submit();
    await settle();
    assert.equal(f.requests.length, 1);
    assert.equal(f.button.disabled, true);
    assert.equal(f.status.dataset.state, 'notice');
    assert.equal(f.requests[0].headers['X-BSRE-Consent-Retry'], undefined);
    await f.submit();
    assert.equal(f.requests.length, 1, 'A second click cannot start a concurrent retry');
    f.advance();
    await completion;
    assert.equal(f.requests.length, 2);
    assert.equal(f.requests[0].body, f.requests[1].body);
    assert.equal(f.requests[1].headers['X-BSRE-Consent-Retry'], '1');
    assert.equal(f.requests[0].headers['X-BSRE-Consent-Decision'], f.requests[1].headers['X-BSRE-Consent-Decision']);
    assert.equal(f.status.dataset.state, 'success');
    await f.submit();
    assert.equal(f.requests.length, 2);
  });
}

test('another BUSY leaves the same body available for manual retry', async () => {
  const f = page({results: [busy, busy, accepted]});
  const completion = f.submit();
  await settle();
  f.advance();
  await completion;
  assert.equal(f.requests.length, 2);
  assert.equal(f.status.dataset.state, 'error');
  assert.equal(f.button.disabled, false);
  assert.equal(f.nextDelay(), undefined);
  await f.submit();
  assert.equal(f.requests.length, 3);
  assert.equal(f.requests[2].body, f.requests[0].body);
});

for (const result of [uncertain, new Error('Synthetic transport loss'), {...busy, retryable: 'true'},
  {...busy, accepted: true, httpStatus: 503}, {...busy, httpStatus: 502}]) {
  test(`uncertain or malformed failure remains manual (${result.code ?? result.message} ${typeof result.retryable} ${result.httpStatus ?? ''})`, async () => {
    const f = page({results: [result, accepted]});
    await f.submit();
    assert.equal(f.requests.length, 1);
    assert.equal(f.nextDelay(), undefined);
    assert.equal(f.status.dataset.state, 'error');
    await f.submit();
    assert.equal(f.requests[1].body, f.requests[0].body);
  });
}

for (const [why, change] of [
  ['edit before delay', f => f.edit()],
  ['changed field without an input event', f => { f.elements.name.value = 'Changed'; }],
  ['withdrawn contact permission', f => { f.elements.contact_consent.checked = false; }],
  ['changed measurement decision', f => f.setConsent({known: true, decision_version: 'OTHER_SYNTHETIC'})],
  ['hidden document', f => { f.document.visibilityState = 'hidden'; }],
  ['pagehide even after the same document returns', f => f.pagehide()],
  ['detached form', f => { f.form.isConnected = false; }],
  ['changed route or origin', f => { f.window.location = new URL(origin + '/elsewhere/'); }],
  ['changed relay endpoint', f => { f.window.BSRELeadConfig.endpoint += '/other'; }],
  ['stale scheduled callback', () => {}],
]) {
  test(`automatic retry cancels after ${why}`, async () => {
    const f = page();
    const completion = f.submit();
    await settle();
    change(f);
    f.advance(why === 'stale scheduled callback' ? 6000 : 1200);
    await completion;
    assert.equal(f.requests.length, 1);
    assert.equal(f.button.disabled, false);
    assert.equal(f.status.dataset.state, 'error');
  });
}
