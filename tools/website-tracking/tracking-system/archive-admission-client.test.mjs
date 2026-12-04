import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {runInNewContext} from 'node:vm';
import {archiveAdmissionClientPaths, transformArchiveAdmissionClient} from './archive-admission-client.mjs';

const archive = process.env.BSRE_ARCHIVE_ADMISSION_TEST_ARCHIVE;
const exactArchive = {skip: archive ? false : 'Set BSRE_ARCHIVE_ADMISSION_TEST_ARCHIVE to the exact private ZIP'};
const archiveHash = '8d79dc4e8c3a2b831d40ce46690ce2e2339bc1803068d046402153ea203abbea';
const origin = 'https://fixture.invalid';
const canonical = '/enquire/off-plan/';
const lead = '/wp-json/bsre/v1/lead';
const now = 1796342400;
const csrf = '1796342400.' + 'f'.repeat(64);
const firstId = '00000000-0000-4000-8000-000000000011';
const nextId = '00000000-0000-4000-8000-000000000022';
const localId = '00000000-0000-4000-8000-000000000033';
const signature = 'a'.repeat(64);
const admissionHeader = 'X-BSRE-Admission';
const leadAssets = archiveAdmissionClientPaths.filter(path => path.endsWith('/lead.js'));
const originals = new Map();

function original(path) {
  if (!originals.size) assert.equal(createHash('sha256').update(readFileSync(archive)).digest('hex'), archiveHash);
  if (!originals.has(path)) {
    const extraction = spawnSync('tar', ['-xOf', archive, 'bsre-enquiries/' + path], {timeout: 10000, maxBuffer: 50000});
    if (extraction.error) throw extraction.error;
    assert.equal(extraction.status, 0, 'Cannot read pinned ' + path);
    originals.set(path, extraction.stdout);
  }
  return originals.get(path);
}

function admission(id = firstId, issued = now) {
  return {request_id: id, admission: {version: 1, request_id: id, issued_at: issued, expires_at: issued + 900,
    audience: 'b'.repeat(64), generation: 'c'.repeat(64), session_hash: 'd'.repeat(64), signature}};
}

function response(result, status = 200) {
  return {ok: status < 300, status, json: async () => result};
}

function fixture({asset = 'assets/lead.js', enforced = true, source, onAdmission, onLead, pagePath, endpoint, token = csrf, eligible = true} = {}) {
  const locale = /^assets\/([^/]+)\/lead.js$/.exec(asset)?.[1]?.toLowerCase();
  const country = ['de-de', 'fr-fr', 'zh-hant-tw'].includes(locale);
  const path = pagePath || (locale ? '/off-plan-dubai-' + locale + '/' : canonical);
  const requestPath = country ? '/wp-json/bsre/v1/offplan-country' + path + 'lead' : lead;
  const requests = [], analytics = [], handlers = new Map(), storage = new Map(), listeners = new Map();
  const button = {dataset: {}, textContent: 'Submit'}, status = {dataset: {}};
  const controls = {name: 'Fictional Fixture', valid: true, contact: true, ads: true, analytics: true};
  const form = {
    dataset: {role: 'off_plan', landingPath: canonical},
    elements: {namedItem(name) {
      if (name === 'contact_consent') return {checked: controls.contact};
      return {value: controls[name] || ''};
    }},
    reportValidity: () => controls.valid,
    querySelector: selector => selector === '[data-bsre-status]' ? status : button,
    addEventListener: (name, handler) => handlers.set(name, handler),
  };
  function snapshot() {
    return {known: true, acknowledged: true, measurement_eligible: eligible, notice_version: 'fixture',
      decision_version: controls.ads ? 'test-consent' : 'test-withdrawn',
      preferences: {analytics: controls.analytics, ad_measurement: controls.ads}};
  }
  let clock = now;
  let localIds = 0;
  class FixtureDate extends Date {
    constructor(...args) { super(...(args.length ? args : [clock * 1000])); }
    static now() { return clock * 1000; }
  }
  const window = {
    location: new URL(origin + path + '?utm_source=fixture&gclid=fixture'),
    BSREWordPress: country ? {countryOffplanPath: path} : {},
    BSRELeadConfig: {endpoint: endpoint || origin + requestPath, csrfToken: token, csrfHeader: 'X-BSRE-CSRF',
      retentionAdmission: enforced, measurementEligible: eligible},
    BSREConsentBridge: {permissions: () => ({analytics: controls.analytics, advertising: controls.ads}),
      measurementEligible: () => eligible, getSnapshot: snapshot, normalizeSnapshot: value => value},
    crypto: {randomUUID() { localIds++; return localId; }},
    CustomEvent: class { constructor(type, {detail} = {}) { this.type = type; this.detail = detail; } },
    sessionStorage: {getItem: key => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value), removeItem: key => storage.delete(key)},
    addEventListener: (name, handler) => listeners.set(name, handler),
    dispatchEvent: event => analytics.push(event),
    setTimeout() {}, clearTimeout() {},
    async fetch(url, options) {
      requests.push({url, options});
      if (url.endsWith('/admission')) return onAdmission ? onAdmission() : response(admission());
      if (onLead) return onLead();
      return response({accepted: true, lead_id: 'BSRE-test-receipt', event_id: 'evt_test_receipt', measurement: snapshot()});
    },
  };
  const document = {readyState: 'complete', referrer: '', querySelector: () => form,
    querySelectorAll: selector => selector === 'form[data-bsre-form]' ? [form] : []};
  runInNewContext(source ?? transformArchiveAdmissionClient(asset, original(asset)).toString('utf8'),
    {window, document, URL, AbortController, Date: FixtureDate});
  return {requests, analytics, button, status, storage, controls, config: window.BSRELeadConfig, requestPath,
    get localIds() { return localIds; },
    advance: seconds => { clock += seconds; },
    withdraw: () => {
      controls.ads = false;
      controls.analytics = false;
      listeners.get('bsre:consent-changed')({detail: {refused: {analytics: true, advertising: true}}});
    },
    submit: () => handlers.get('submit')({preventDefault() {}}),
  };
}

test('rejects unpinned and unsupported archive members', () => {
  assert.equal(archiveAdmissionClientPaths.length, 8);
  assert.throws(() => transformArchiveAdmissionClient('assets/lead.js', Buffer.from('foreign')), /Unexpected archive client bytes/);
  assert.throws(() => transformArchiveAdmissionClient('assets/toString', Buffer.alloc(0)), /Unexpected archive client bytes/);
});

test('all seven archive clients use their route sibling and preserve the legacy body and visible labels', exactArchive, async () => {
  for (const asset of leadAssets) {
    const current = fixture({asset});
    const legacy = fixture({asset, source: original(asset).toString('utf8')});
    await current.submit();
    await legacy.submit();
    assert.equal(current.status.dataset.state, 'success', asset);
    assert.equal(current.status.textContent, legacy.status.textContent, asset);
    assert.equal(current.button.textContent, legacy.button.textContent, asset);
    const [prepare, submit] = current.requests;
    assert.equal(current.requests.length, 2, asset);
    assert.equal(prepare.url, origin + current.requestPath.replace(/lead$/, 'admission'), asset);
    assert.equal(submit.url, origin + current.requestPath, asset);
    assert.equal(prepare.options.method, 'POST');
    assert.equal(prepare.options.credentials, 'same-origin');
    assert.equal(prepare.options.redirect, 'error');
    assert.equal(prepare.options.cache, 'no-store');
    assert.equal(prepare.options.body, '{}');
    assert.deepEqual({...prepare.options.headers}, {'Content-Type': 'application/json', 'X-BSRE-CSRF': csrf});
    assert.equal(submit.options.redirect, 'error');
    assert.deepEqual(JSON.parse(submit.options.headers[admissionHeader]), admission().admission);
    const {request_id, ...body} = JSON.parse(submit.options.body);
    assert.equal(request_id, firstId);
    const {request_id: legacyId, ...legacyBody} = JSON.parse(legacy.requests[0].options.body);
    assert.equal(legacyId, localId);
    assert.deepEqual(body, legacyBody, asset);
    assert.equal(current.localIds, 0);
    assert.ok(current.analytics.length > 0, asset);
    const publicData = JSON.stringify([prepare.url, prepare.options, submit.url, submit.options.body,
      Object.entries(submit.options.headers).filter(([name]) => name !== admissionHeader), [...current.storage], current.analytics]);
    assert.ok(!publicData.includes(signature) && !publicData.includes('session_hash'));
  }
});

test('the bootstrap selects enforcement only for the exact server marker', exactArchive, async () => {
  const member = 'assets/wordpress.js';
  const client = transformArchiveAdmissionClient('bsre-enquiries/' + member, original(member)).toString('utf8');
  for (const value of ['ENFORCED', true, 'DISABLED', undefined]) {
    const bootstrap = new URL(origin + '/wp-json/bsre/v1/context');
    const endpoint = new URL(origin + lead);
    const window = {
      BSREWordPress: {contextEndpoint: bootstrap.href, leadEndpoint: endpoint.href},
      location: new URL(origin + canonical),
      setTimeout: (callback, delay) => { if (delay === 2100) queueMicrotask(callback); },
      clearTimeout() {}, setInterval() {}, addEventListener() {}, dispatchEvent() {}, CustomEvent: class {},
      fetch: async () => response({csrf_token: csrf, expires_in: 7200, minimum_delay_ms: 2100, retention_admission: value}),
    };
    runInNewContext(client, {window, URL, AbortController});
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(window.BSRELeadConfig.endpoint, endpoint.href);
    assert.equal(window.BSRELeadConfig.retentionAdmission, value === 'ENFORCED');
  }
});

test('enabled clients fail before posting a lead when proof is missing, crossed, or expires before capture', exactArchive, async () => {
  const fresh = admission();
  for (const badResult of [null, {request_id: firstId}, {...fresh, admission: admission(nextId).admission}, admission(firstId, now - 900)]) {
    const page = fixture({onAdmission: () => response(badResult)});
    await page.submit();
    assert.equal(page.requests.length, 1);
    assert.match(page.requests[0].url, /\/admission$/);
    assert.equal(page.localIds, 0);
    assert.equal(page.status.dataset.state, 'error');
    assert.equal(page.button.disabled, false);
  }
  for (const setup of [{endpoint: 'https://foreign.invalid' + lead}, {endpoint: origin + '/other-route'}, {token: ''}]) {
    const page = fixture(setup);
    await page.submit();
    assert.equal(page.requests.length, 0);
    assert.equal(page.localIds, 0);
  }
});

test('an uncertain attempt resends only its unchanged body and original proof, even after expiry', exactArchive, async () => {
  let leadCalls = 0;
  const page = fixture({onLead() {
    if (++leadCalls === 1) throw new Error('Synthetic lost acknowledgement');
    return response({accepted: true, lead_id: 'BSRE-test-receipt', event_id: 'evt_test_receipt'});
  }});
  await page.submit();
  page.advance(901);
  page.controls.name = 'Changed Fixture';
  await page.submit();
  assert.equal(page.requests.length, 2);
  page.controls.name = 'Fictional Fixture';
  await page.submit();
  assert.equal(page.requests.length, 3);
  const [, first, retry] = page.requests;
  assert.equal(retry.options.body, first.options.body);
  assert.equal(retry.options.headers[admissionHeader], first.options.headers[admissionHeader]);
  assert.equal(retry.options.headers['X-BSRE-Consent-Retry'], '1');
  assert.equal(page.localIds, 0);
  assert.equal(page.status.dataset.state, 'success');
});

test('proof acquisition blocks concurrent submits and reevaluates consent before freezing the body', exactArchive, async () => {
  let resolvePreparation;
  const page = fixture({onAdmission: () => new Promise(resolve => { resolvePreparation = resolve; })});
  const originalSubmit = page.submit();
  assert.equal(page.button.disabled, true);
  assert.match(page.button.textContent, /Sending/);
  await page.submit();
  assert.equal(page.requests.length, 1);
  page.withdraw();
  resolvePreparation(response(admission()));
  await originalSubmit;
  assert.equal(page.requests.length, 2);
  assert.deepEqual(JSON.parse(page.requests[1].options.body).attribution, {first: null, last: null});
  assert.equal(page.requests[1].options.headers['X-BSRE-Consent-Decision'], 'test-withdrawn');
  assert.equal(page.analytics.length, 0);
});

test('contact consent revoked during proof acquisition prevents posting a lead', exactArchive, async () => {
  let resolvePreparation;
  const page = fixture({onAdmission: () => new Promise(resolve => { resolvePreparation = resolve; })});
  const originalSubmit = page.submit();
  page.controls.contact = false;
  resolvePreparation(response(admission()));
  await originalSubmit;
  assert.equal(page.requests.length, 1);
  assert.equal(page.button.disabled, false);
  assert.equal(page.status.dataset.state, 'error');
});

test('a definite validation rejection permits a corrected submission with a fresh ID and proof', exactArchive, async () => {
  let prepared = 0, submitted = 0;
  const page = fixture({
    onAdmission: () => response(admission(++prepared === 1 ? firstId : nextId)),
    onLead: () => ++submitted === 1 ? response({accepted: false, code: 'VALIDATION_FAILED'}, 422)
      : response({accepted: true, lead_id: 'BSRE-test-receipt', event_id: 'evt_test_receipt'}),
  });
  await page.submit();
  assert.equal(page.status.dataset.state, 'error');
  page.controls.name = 'Corrected Fixture';
  await page.submit();
  assert.equal(page.requests.length, 4);
  assert.equal(JSON.parse(page.requests[1].options.body).request_id, firstId);
  assert.equal(JSON.parse(page.requests[3].options.body).request_id, nextId);
  assert.equal(JSON.parse(page.requests[3].options.headers[admissionHeader]).request_id, nextId);
  assert.equal(page.localIds, 0);
  assert.equal(page.status.dataset.state, 'success');
});

test('disabled transport uses the legacy UUID and never binds a new proof to an earlier uncertain submission', exactArchive, async () => {
  const page = fixture({enforced: false, onLead() { throw new Error('Synthetic lost acknowledgement'); }});
  await page.submit();
  assert.equal(page.localIds, 1);
  assert.equal(page.requests.length, 1);
  assert.equal(page.requests[0].url, origin + lead);
  assert.equal(JSON.parse(page.requests[0].options.body).request_id, localId);
  assert.equal(Object.hasOwn(page.requests[0].options.headers, admissionHeader), false);
  page.config.retentionAdmission = true;
  await page.submit();
  assert.equal(page.requests.length, 1);
  assert.equal(page.localIds, 1);
  assert.equal(page.status.dataset.state, 'error');
});
