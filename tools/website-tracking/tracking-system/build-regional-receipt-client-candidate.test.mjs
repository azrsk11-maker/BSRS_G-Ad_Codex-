import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {createHash, randomUUID} from 'node:crypto';
import {existsSync, readFileSync} from 'node:fs';
import {test} from 'node:test';
import {fileURLToPath} from 'node:url';
import {runInNewContext} from 'node:vm';
import {buildRegionalReceiptClientCandidate} from './build-regional-receipt-client-candidate.mjs';

const archive = process.env.BSRE_REGIONAL_RECEIPT_TEST_ARCHIVE ?? fileURLToPath(new URL(
  '../../../../../withdrawal-reload-next-20261130/bsre-enquiries-0.2.35-r2-german-withdrawal-PRIVATE-REVIEW.zip', import.meta.url));
const available = existsSync(archive) || Boolean(process.env.BSRE_REGIONAL_RECEIPT_TEST_ARCHIVE);
const exactArchive = {skip: available ? false : 'Private exact Enquiries archive unavailable'};
const origin = 'https://blackswanrealestate.ae';
const canonical = '/enquire/off-plan/';
const csrf = 'fixture-scoped-csrf';
const fields = {name: 'TEST synthetic regional buyer', phone: '+971500000000', email: 'regional@example.invalid',
  country: 'UAE', area: 'Synthetic', budget: 'To discuss', timeline: 'Within 1 month', funding: 'To discuss',
  property_type: 'Apartment', property_details: 'Synthetic only'};
const profiles = [
  {locale: 'fr-FR', path: '/off-plan-dubai-fr-fr/', received: 'Votre demande précédente a bien été reçue.', unconfirmed: 'reste à confirmer', button: 'Demande reçue'},
  {locale: 'zh-Hant-TW', path: '/off-plan-dubai-zh-hant-tw/', received: '我們已收到您先前的詢問。', unconfirmed: '仍無法確認', button: '已收到詢問'},
];

test('rejects an unsupported locale or unpinned input without the private archive', () => {
  for (const locale of ['fr-FR', 'zh-Hant-TW', 'en-FR', 'de-DE']) {
    assert.throws(() => buildRegionalReceiptClientCandidate(Buffer.from('foreign'), locale), /SOURCE_CHANGED/);
  }
});

function extract(locale) {
  const member = `bsre-enquiries/assets/${locale}/lead.js`;
  const result = spawnSync('tar', ['-xOf', archive, member], {timeout: 10000, maxBuffer: 50000});
  if (result.error) throw result.error;
  assert.equal(result.status, 0, `Cannot read exact ${locale} from the pinned archive`);
  assert(result.stdout.length > 25000 && result.stdout.length < 29000);
  return result.stdout;
}

function fixture(profile, {noProof = false, lose = true, validationFailure = false, statusUnconfirmed = false, proofUnavailable} = {}) {
  const base = '/wp-json/bsre/v1/offplan-country' + profile.path;
  const methods = [], intakes = [], receipts = new Map();
  const id = randomUUID();
  const proof = id + '.1781045000.' + 'e'.repeat(64);
  const original = extract(profile.locale);
  const client = buildRegionalReceiptClientCandidate(original, profile.locale);

  function page({store = new Map(), blank = false, flag = true, location = profile.path, configured = location,
    endpoint = origin + base + 'lead', blockedStorage = false, role = 'off_plan', code = client, eligible = false} = {}) {
    const handlers = new Map();
    const button = {textContent: 'Submit', dataset: {}};
    const status = {dataset: {}};
    const events = [];
    const controls = {contact: !blank, valid: !blank, website: ''};
    const form = {
      dataset: {role, landingPath: canonical, campaign: 'SYNTHETIC'},
      elements: {namedItem(key) {
        if (key === 'contact_consent') return {checked: controls.contact};
        if (key === 'marketing_consent') return {checked: false};
        if (key === 'website') return {value: controls.website};
        return {value: blank ? '' : fields[key] || ''};
      }},
      querySelector: selector => selector === '[data-bsre-status]' ? status : button,
      reportValidity: () => controls.valid,
      addEventListener: (type, listener) => handlers.set(type, listener),
    };
    const window = {
      location: new URL(origin + location), crypto: {randomUUID}, setTimeout, clearTimeout,
      BSREWordPress: {countryOffplanPath: configured, regionalReceiptRecovery: flag},
      BSRELeadConfig: {endpoint, csrfToken: csrf, measurementEligible: eligible},
      BSREConsentBridge: {permissions: () => ({analytics: eligible, advertising: eligible}), measurementEligible: () => eligible,
        getSnapshot: () => ({known: true, acknowledged: true, decision_version: 'test',
          measurement_eligible: eligible, preferences: {analytics: eligible, ad_measurement: eligible}}),
        normalizeSnapshot: value => value},
      sessionStorage: {
        getItem(key) { if (blockedStorage) throw Error('no storage'); return store.get(key) ?? null; },
        setItem(key, value) { if (blockedStorage) throw Error('no storage'); store.set(key, value); },
        removeItem(key) { store.delete(key); },
      },
      addEventListener() {}, dispatchEvent: event => events.push(event),
      CustomEvent: class { constructor(type, options) { this.type = type; this.detail = options.detail; } },
      async fetch(url, options) {
        assert(url.startsWith(origin + base));
        const operation = url.slice((origin + base).length);
        methods.push(operation);
        assert.equal(options.method, 'POST');
        assert.equal(options.credentials, 'same-origin');
        assert.equal(options.headers['X-BSRE-CSRF'], csrf);
        const body = JSON.parse(options.body);
        const response = (status, value) => ({status, ok: status >= 200 && status < 300, json: async () => value});
        if (operation === 'receipt-recovery/proof' || operation === 'receipt-recovery/status') {
          assert.equal(options.headers['X-BSRE-Consent-Decision'], 'none');
          assert.equal(options.cache, 'no-store');
          if (operation.endsWith('/proof')) {
            assert.deepEqual(body, {});
            const unavailable = proofUnavailable ? await proofUnavailable() : noProof;
            return unavailable ? response(503, {}) : response(200, {proof, request_id: id, expires_in: 900});
          }
          assert.deepEqual(body, {proof});
          const received = receipts.get(id);
          return response(200, received && !statusUnconfirmed ? {status: 'ACCEPTED', reference: received.lead_id} : {status: 'UNCONFIRMED'});
        }
        assert.equal(operation, 'lead');
        assert.equal(body.role, 'off_plan');
        assert.equal(body.landing_page, origin + canonical);
        assert.equal(body.contact_consent, true);
        assert.equal(body.marketing_consent, false);
        assert.deepEqual(body.attribution, {first: null, last: null});
        intakes.push({body: options.body, retry: options.headers['X-BSRE-Consent-Retry'], id: body.request_id});
        if (validationFailure) {
          validationFailure = false;
          return response(422, {accepted: false, code: 'VALIDATION_FAILED'});
        }
        if (!receipts.has(body.request_id)) receipts.set(body.request_id,
          {accepted: true, lead_id: 'BSRE-' + randomUUID(), event_id: 'evt_' + randomUUID()});
        if (lose) { lose = false; return response(503, {accepted: false}); }
        return response(200, receipts.get(body.request_id));
      },
    };
    const document = {readyState: 'complete', referrer: '', querySelector: () => form,
      querySelectorAll: selector => selector === 'form[data-bsre-form]' ? [form] : []};
    runInNewContext(code, {window, document, URL, AbortController});
    const measurement = [];
    for (const target of ['ads', 'ga4']) window.BSREMeasurement.connect(target, event => measurement.push(event));
    return {submit: () => handlers.get('submit')?.({preventDefault() {}}), form, controls, status, button, store, measurement, events};
  }

  return {page, key: 'BSRE_REGIONAL_PENDING_ENQUIRY_V1:' + profile.path, methods, intakes, receipts, id, proof, client, original};
}

for (const profile of profiles) {
  test(`${profile.locale} pins and deterministically derives only its archived client`, exactArchive, () => {
    const archiveSha = createHash('sha256').update(readFileSync(archive)).digest('hex');
    assert.equal(archiveSha, '8d79dc4e8c3a2b831d40ce46690ce2e2339bc1803068d046402153ea203abbea');
    const {original, client} = fixture(profile);
    assert.equal(buildRegionalReceiptClientCandidate(original, profile.locale), client);
    assert.throws(() => buildRegionalReceiptClientCandidate(Buffer.concat([original, Buffer.from('\n')]), profile.locale), /SOURCE_CHANGED/);
    assert.throws(() => buildRegionalReceiptClientCandidate(original, profiles.find(item => item !== profile).locale), /SOURCE_CHANGED/);
  });

  test(`${profile.locale} retains the exact same-document lead after a lost acknowledgement`, exactArchive, async () => {
    const {page, key, methods, intakes, receipts, id, proof} = fixture(profile);
    const initial = page();
    await Promise.all([initial.submit(), initial.submit()]);
    assert.deepEqual(methods, ['receipt-recovery/proof', 'lead']);
    assert.equal(initial.status.dataset.state, 'error');
    assert.deepEqual([...initial.store], [[key, proof]]);
    await initial.submit();
    assert.equal(initial.status.dataset.state, 'success');
    assert.deepEqual(methods, ['receipt-recovery/proof', 'lead', 'lead']);
    assert.deepEqual(intakes.map(item => item.id), [id, id]);
    assert.equal(intakes[0].body, intakes[1].body);
    assert.deepEqual(intakes.map(item => item.retry), [undefined, '1']);
    assert.equal(initial.store.size, 0);
    assert.equal(receipts.size, 1);
    assert.deepEqual(initial.measurement, []);
    assert.deepEqual(initial.events, []);
  });

  test(`${profile.locale} blank reload uses status only and clears its own proof on success`, exactArchive, async () => {
    const {page, key, methods, intakes, receipts, id, proof} = fixture(profile);
    const otherKey = 'BSRE_REGIONAL_PENDING_ENQUIRY_V1:' + profiles.find(item => item !== profile).path;
    const initial = page({store: new Map([[otherKey, '1']])});
    await initial.submit();
    assert.equal(initial.store.get(key), proof);
    const reload = page({store: initial.store, blank: true});
    assert.equal(reload.form.noValidate, true);
    await Promise.all([reload.submit(), reload.submit()]);
    await reload.submit();
    assert.deepEqual(methods, ['receipt-recovery/proof', 'lead', 'receipt-recovery/status']);
    assert.equal(intakes.length, 1);
    assert.equal(reload.status.dataset.state, 'success');
    assert(reload.status.textContent.includes(profile.received));
    assert(reload.status.textContent.includes(receipts.get(id).lead_id));
    assert.equal(reload.button.textContent, profile.button);
    assert.deepEqual([...reload.store], [[otherKey, '1']]);
    assert.deepEqual([...initial.events, ...reload.events, ...initial.measurement, ...reload.measurement], []);
  });

  test(`${profile.locale} marker without proof and unconfirmed status keep the original enquiry on hold`, exactArchive, async () => {
    for (const noProof of [true, false]) {
      const {page, key, methods, proof} = fixture(profile, {noProof, statusUnconfirmed: true});
      const initial = page();
      await initial.submit();
      const reload = page({store: initial.store});
      await reload.submit();
      assert.deepEqual(methods, noProof ? ['receipt-recovery/proof', 'lead'] :
        ['receipt-recovery/proof', 'lead', 'receipt-recovery/status']);
      assert.equal(reload.store.get(key), noProof ? '1' : proof);
      assert(reload.status.textContent.includes(profile.unconfirmed));
      assert.deepEqual(reload.events, []);
    }
  });

  test(`${profile.locale} recovery still emits no measurement with an otherwise permissive fixture`, exactArchive, async () => {
    const {page, methods} = fixture(profile);
    const initial = page({eligible: true});
    await initial.submit();
    const reload = page({store: initial.store, blank: true, eligible: true});
    await reload.submit();
    assert.equal(reload.status.dataset.state, 'success');
    assert.deepEqual(methods, ['receipt-recovery/proof', 'lead', 'receipt-recovery/status']);
    assert.deepEqual([...initial.events, ...reload.events, ...initial.measurement, ...reload.measurement], []);
  });

  test(`${profile.locale} keeps original intake with recovery or tab storage unavailable`, exactArchive, async () => {
    const {page, key, methods, intakes, original} = fixture(profile);
    const inactive = page({flag: false, store: new Map([[key, '1']])});
    const stock = page({code: original, flag: false});
    await inactive.submit();
    await stock.submit();
    assert.deepEqual(methods, ['lead', 'lead']);
    assert.equal(inactive.status.dataset.state, 'error');
    assert.equal(stock.status.dataset.state, 'success');
    assert.equal(inactive.form.noValidate, undefined);
    assert.equal(inactive.store.get(key), '1');
    assert.notEqual(intakes[0].id, intakes[1].id);

    const blocked = fixture(profile);
    const inPage = blocked.page({blockedStorage: true});
    await inPage.submit();
    await inPage.submit();
    assert.deepEqual(blocked.methods, ['receipt-recovery/proof', 'lead', 'lead']);
    assert.equal(blocked.intakes[0].body, blocked.intakes[1].body);
    assert.equal(inPage.status.dataset.state, 'success');
    assert.equal(inPage.store.size, 0);
  });

  test(`${profile.locale} holds on incorrect page, configured country, role and endpoint`, exactArchive, async () => {
    const {page, methods} = fixture(profile);
    const other = profiles.find(item => item !== profile);
    const rest = '/wp-json/bsre/v1/offplan-country' + profile.path + 'lead';
    for (const options of [
      {location: other.path}, {configured: other.path}, {location: canonical}, {role: 'resale'},
      {endpoint: 'https://foreign.invalid' + rest}, {endpoint: origin + rest + '?query=1'},
      {endpoint: origin + '/wp-json/bsre/v1/offplan-country' + other.path + 'lead'},
      {endpoint: origin + '/wp-json/bsre/v1/lead'}, {endpoint: rest},
    ]) {
      const out = page(options);
      await out.submit();
      assert.equal(out.store.size, 0);
    }
    assert.deepEqual(methods, []);
  });

  for (const [field, label, disallowed] of [
    ['contact', 'contact consent', false], ['valid', 'required fields', false], ['website', 'the honeypot', 'filled'],
  ]) {
    test(`${profile.locale} rechecks ${label} after delayed proof and discards the unused ID`, exactArchive, async () => {
      let releaseProof;
      const proofResponse = new Promise(resolve => { releaseProof = resolve; });
      let proofCalls = 0;
      const {page, key, id, methods, intakes} = fixture(profile, {lose: false,
        proofUnavailable: () => ++proofCalls === 1 ? proofResponse : true});
      const initial = page();
      const allowed = initial.controls[field];
      const pendingProof = initial.submit();
      assert.deepEqual(methods, ['receipt-recovery/proof']);
      initial.controls[field] = disallowed;
      releaseProof(false);
      await pendingProof;
      assert.deepEqual(methods, ['receipt-recovery/proof']);
      assert.deepEqual(intakes, []);
      assert.deepEqual([...initial.store], []);
      assert.deepEqual([...initial.events, ...initial.measurement], []);
      if (field !== 'valid') assert.equal(initial.status.dataset.state, 'error');

      initial.controls[field] = allowed;
      await initial.submit();
      assert.deepEqual(methods, ['receipt-recovery/proof', 'receipt-recovery/proof', 'lead']);
      assert.notEqual(intakes[0].id, id);
      assert.equal(initial.status.dataset.state, 'success');
      assert.equal(initial.store.has(key), false);
    });
  }

  test(`${profile.locale} explicit native preacceptance rejection permits a corrected new attempt`, exactArchive, async () => {
    const {page, methods, intakes} = fixture(profile, {validationFailure: true, noProof: true, lose: false});
    const initial = page();
    await initial.submit();
    assert.equal(initial.status.dataset.state, 'error');
    assert.equal(initial.store.size, 0);
    await initial.submit();
    assert.equal(initial.status.dataset.state, 'success');
    assert.notEqual(intakes[0].id, intakes[1].id);
    assert.deepEqual(methods, ['receipt-recovery/proof', 'lead', 'receipt-recovery/proof', 'lead']);
  });
}
