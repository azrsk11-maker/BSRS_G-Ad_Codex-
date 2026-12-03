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
const countryCsrf = '1781045000.' + 'f'.repeat(64);
const grantedDecision = 'a'.repeat(32);
const deniedDecision = 'b'.repeat(32);
const countryNotice = 'synthetic-country-notice';
const fields = {name: 'TEST synthetic regional buyer', phone: '+971500000000', email: 'regional@example.invalid',
  country: 'UAE', area: 'Synthetic', budget: 'To discuss', timeline: 'Within 1 month', funding: 'To discuss',
  property_type: 'Apartment', property_details: 'Synthetic only'};
const profiles = [
  {locale: 'fr-FR', path: '/off-plan-dubai-fr-fr/', received: 'Votre demande précédente a bien été reçue.', unconfirmed: 'reste à confirmer', button: 'Demande reçue',
    previousSha256: '20b42b8eabd247b6d48b31465e05de6d61667519d5ae6366312c456a4a6ae592'},
  {locale: 'zh-Hant-TW', path: '/off-plan-dubai-zh-hant-tw/', received: '我們已收到您先前的詢問。', unconfirmed: '仍無法確認', button: '已收到詢問',
    previousSha256: 'edb43d48c35c20b3f2eaafefa91d4933429c5f08f093ca601d1a63c3d10b0af7'},
  {locale: 'de-DE', path: '/off-plan-dubai-de-de/', received: 'Ihre frühere Anfrage ist bei uns eingegangen.', unconfirmed: 'noch nicht bestätigen',
    button: 'Anfrage erhalten', paid: true},
  ...['en-DE', 'en-FR', 'en-TW'].map(locale => ({locale, path: `/off-plan-dubai-${locale.toLowerCase()}/`,
    received: 'Your earlier enquiry was received.', unconfirmed: 'still cannot confirm', button: 'Enquiry received', paid: true, generic: true})),
];

test('rejects an unsupported locale or unpinned input without the private archive', () => {
  for (const locale of ['fr-FR', 'zh-Hant-TW', 'en-FR', 'de-DE', 'en-IN', 'hi-IN']) {
    assert.throws(() => buildRegionalReceiptClientCandidate(Buffer.from('foreign'), locale), /SOURCE_CHANGED/);
  }
});

function extract(asset) {
  const result = spawnSync('tar', ['-xOf', archive, `bsre-enquiries/assets/${asset}`], {timeout: 10000, maxBuffer: 50000});
  if (result.error) throw result.error;
  assert.equal(result.status, 0, `Cannot read exact ${asset} from the pinned archive`);
  assert(result.stdout.length > 0 && result.stdout.length < 30000);
  return result.stdout;
}

const hash = bytes => createHash('sha256').update(bytes).digest('hex');

function countrySnapshot(granted) {
  return {known: true, acknowledged: true, measurement_eligible: granted,
    decision_version: granted ? grantedDecision : deniedDecision, notice_version: countryNotice,
    preferences: {analytics: false, ad_measurement: granted, personalization: false}, preference_days: 180,
    preference_expires_at: Math.floor(Date.now()/1000) + 3600, choice_base: 'ac1.1.' + 'c'.repeat(64)};
}

function fixture(profile, {noProof = false, lose = true, validationFailure = false, statusUnconfirmed = false, proofUnavailable} = {}) {
  const base = '/wp-json/bsre/v1/offplan-country' + profile.path;
  const methods = [], intakes = [], receipts = new Map();
  const id = randomUUID();
  const proof = id + '.1781045000.' + 'e'.repeat(64);
  const original = extract(profile.generic ? 'lead.js' : `${profile.locale}/lead.js`);
  const client = buildRegionalReceiptClientCandidate(original, profile.locale);

  function page({store = new Map(), blank = false, flag = true, location = profile.path, configured = location,
    endpoint = origin + base + 'lead', blockedStorage = false, role = 'off_plan', code = client, eligible = false,
    countryChoice, name = fields.name} = {}) {
    const handlers = new Map();
    const listeners = new Map();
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
        return {value: blank ? '' : key === 'name' ? name : fields[key] || ''};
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
      addEventListener(type, callback) { listeners.set(type, [...(listeners.get(type) ?? []), callback]); },
      dispatchEvent(event) {
        events.push(event);
        for (const callback of listeners.get(event.type) ?? []) callback(event);
      },
      CustomEvent: class { constructor(type, options) { this.type = type; this.detail = options.detail; } },
      async fetch(url, options) {
        assert(url.startsWith(origin + base));
        const operation = url.slice((origin + base).length);
        methods.push(operation);
        assert.equal(options.method, 'POST');
        assert.equal(options.credentials, 'same-origin');
        const body = JSON.parse(options.body);
        const response = (status, value) => ({status, ok: status >= 200 && status < 300, json: async () => value});
        if (operation === 'ad-choice') {
          assert.equal(options.headers['X-BSRE-CSRF'], countryCsrf);
          assert.deepEqual(body, {ad_measurement: false, notice_version: countryNotice, choice_base: ''});
          return response(200, {ok: true, ...countrySnapshot(false)});
        }
        assert.equal(options.headers['X-BSRE-CSRF'], csrf);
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
        const decision = options.headers['X-BSRE-Consent-Decision'];
        intakes.push({body: options.body, retry: options.headers['X-BSRE-Consent-Retry'], decision, id: body.request_id});
        if (validationFailure) {
          validationFailure = false;
          return response(422, {accepted: false, code: 'VALIDATION_FAILED'});
        }
        if (!receipts.has(body.request_id)) {
          receipts.set(body.request_id, {accepted: true, lead_id: 'BSRE-' + randomUUID(), event_id: 'evt_' + randomUUID(),
            measurement: countrySnapshot(decision === grantedDecision)});
        }
        if (lose) { lose = false; return response(503, {accepted: false}); }
        return response(200, options.headers['X-BSRE-Consent-Retry'] === '1'
          ? {...receipts.get(body.request_id), measurement: countrySnapshot(false)} : receipts.get(body.request_id));
      },
    };
    const document = {readyState: 'complete', referrer: '', querySelector: () => form,
      querySelectorAll: selector => selector === 'form[data-bsre-form]' ? [form] : []};
    const globals = {window, document, URL, AbortController};
    let withdraw;
    if (countryChoice !== undefined) {
      let buttons = 0, cookie = '';
      const german = profile.locale === 'de-DE';
      delete window.BSREConsentBridge;
      window.BSREGoogleConfig = {country_path: profile.path, enabled: true, advertising_enabled: true,
        country_privacy_language: german ? 'de-DE' : 'en', country_notice_version: countryNotice,
        country_privacy_url: origin + '/property-enquiry-privacy-notice' + (german ? '-de-de/' : '/'),
        choice_endpoint: origin + base + 'ad-choice'};
      window.localStorage = {getItem() { return null; }, setItem() {}, removeItem() {}};
      Object.defineProperty(document, 'cookie', {get: () => cookie,
        set: update => { cookie = update.includes('Max-Age=0') ? '' : update.split(';')[0]; }});
      document.createElement = kind => {
        const index = kind === 'button' ? ++buttons : 0;
        return {append() {}, appendChild() {}, setAttribute() {}, addEventListener(type, callback) {
          if (index === 2 && type === 'click') withdraw = () => callback({isTrusted: true});
        }};
      };
      document.querySelector = selector => selector === 'main' ? {appendChild() {}} : form;
      Object.assign(globals, {location: window.location, fetch: window.fetch, CustomEvent: window.CustomEvent});
      const bridge = extract('country-advertising-consent.js');
      assert.equal(hash(bridge), '94ca4c19aa2e2997cbfc429dd2bca7caaefe4e0250a33912cd1a83b1638ac082');
      runInNewContext(bridge.toString('utf8'), globals);
    }
    runInNewContext(code, globals);
    if (countryChoice !== undefined) {
      window.dispatchEvent(new window.CustomEvent('bsre:transport-ready', {detail: {countryChoiceCsrfToken: countryCsrf,
        countryMeasurement: countryChoice === 'anonymous' ? null : countrySnapshot(countryChoice === 'granted')}}));
    }
    const measurement = [];
    for (const target of ['ads', 'ga4']) window.BSREMeasurement.connect(target, event => measurement.push(event));
    return {submit: () => handlers.get('submit')?.({preventDefault() {}}), form, controls, status, button, store, measurement, events,
      withdraw, choice: () => window.BSREConsentBridge.getSnapshot(), canLoadAds: () => window.BSREMeasurement.canLoad('advertising')};
  }

  return {page, key: 'BSRE_REGIONAL_PENDING_ENQUIRY_V1:' + profile.path, methods, intakes, receipts, id, proof, client, original};
}

for (const profile of profiles) {
  test(`${profile.locale} pins and deterministically derives only its archived client`, exactArchive, () => {
    const archiveSha = hash(readFileSync(archive));
    assert.equal(archiveSha, '8d79dc4e8c3a2b831d40ce46690ce2e2339bc1803068d046402153ea203abbea');
    const {original, client} = fixture(profile);
    assert.equal(buildRegionalReceiptClientCandidate(original, profile.locale), client);
    assert.throws(() => buildRegionalReceiptClientCandidate(Buffer.concat([original, Buffer.from('\n')]), profile.locale), /SOURCE_CHANGED/);
    assert.throws(() => buildRegionalReceiptClientCandidate(original, profiles.find(item => item !== profile).locale), /SOURCE_CHANGED/);
    if (profile.previousSha256) assert.equal(hash(client), profile.previousSha256);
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

test('three English outputs from one pinned generic asset have distinct exact route bindings', exactArchive, async () => {
  const english = profiles.filter(profile => profile.generic);
  const original = extract('lead.js');
  const outputs = english.map(profile => buildRegionalReceiptClientCandidate(original, profile.locale));
  assert.equal(new Set(outputs.map(hash)).size, english.length);
  const store = new Map();
  for (const [index, profile] of english.entries()) {
    const {page, methods, key} = fixture(profile);
    for (const [other, code] of outputs.entries()) {
      if (index !== other) await page({code, store}).submit();
    }
    assert.deepEqual(methods, []);
    assert.equal(store.has(key), false);
    await page({store}).submit();
    assert.deepEqual(methods, ['receipt-recovery/proof', 'lead']);
    assert.equal(store.has(key), true);
  }
  assert.equal(store.size, 3);
  assert.throws(() => buildRegionalReceiptClientCandidate(extract('en-IN/lead.js'), 'en-IN'), /SOURCE_CHANGED/);
  assert.throws(() => buildRegionalReceiptClientCandidate(original, 'en-IN'), /SOURCE_CHANGED/);
});

const inertName = 'Synthetic consent-state buyer';
const measureEvents = (...pages) => pages.flatMap(page => page.events.filter(event => event.type === 'bsre:measurement'));

for (const profile of profiles.filter(entry => entry.paid)) {
  test(`${profile.locale} original accepted lead retains the exact Ads-only purpose`, exactArchive, async () => {
    const {page, methods, intakes} = fixture(profile, {lose: false});
    const ordinary = page({countryChoice: 'granted', name: inertName});
    assert.equal(ordinary.canLoadAds(), true);
    await ordinary.submit();
    assert.deepEqual(methods, ['receipt-recovery/proof', 'lead']);
    assert.equal(intakes[0].decision, grantedDecision);
    assert.equal(ordinary.status.dataset.state, 'success');
    assert.equal(measureEvents(ordinary).length, 1);
    assert.deepEqual(ordinary.measurement.map(item => item.event_name), ['accepted_enquiry']);
  });

  test(`${profile.locale} reload never adds measurement after an anonymous or consented lost lead`, exactArchive, async () => {
    for (const [firstChoice, nextChoice, firstDecision] of [
      ['anonymous', 'granted', 'none'], ['granted', 'granted', grantedDecision], ['granted', 'denied', grantedDecision],
    ]) {
      const {page, methods, intakes} = fixture(profile);
      const initial = page({countryChoice: firstChoice, name: inertName});
      assert.equal(initial.canLoadAds(), firstChoice === 'granted');
      await initial.submit();
      assert.equal(intakes[0].decision, firstDecision);
      assert.equal(initial.status.dataset.state, 'error');
      const fresh = page({countryChoice: nextChoice, store: initial.store, blank: true, name: inertName});
      assert.equal(fresh.canLoadAds(), nextChoice === 'granted');
      await fresh.submit();
      assert.equal(fresh.status.dataset.state, 'success');
      assert.deepEqual(methods, ['receipt-recovery/proof', 'lead', 'receipt-recovery/status']);
      assert.deepEqual([...measureEvents(initial, fresh), ...initial.measurement, ...fresh.measurement], []);
    }
  });

  test(`${profile.locale} same-document retry after withdrawal keeps the original body without measurement`, exactArchive, async () => {
    const {page, key, methods, intakes, receipts} = fixture(profile);
    const initial = page({countryChoice: 'granted', name: inertName});
    await initial.submit();
    assert.equal(initial.status.dataset.state, 'error');
    assert.equal(initial.store.has(key), true);
    initial.withdraw();
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(initial.choice().decision_version, deniedDecision);
    assert.equal(initial.canLoadAds(), false);

    await initial.submit();
    assert.equal(initial.status.dataset.state, 'success');
    assert.deepEqual(methods, ['receipt-recovery/proof', 'lead', 'ad-choice', 'lead']);
    assert.equal(intakes[0].body, intakes[1].body);
    assert.deepEqual(intakes.map(item => item.decision), [grantedDecision, grantedDecision]);
    assert.deepEqual(intakes.map(item => item.retry), [undefined, '1']);
    assert.equal(receipts.size, 1);
    assert.equal(initial.store.has(key), false);
    assert.deepEqual([...measureEvents(initial), ...initial.measurement], []);
  });

  test(`${profile.locale} withdrawal while proof is pending uses the newer denied country choice`, exactArchive, async () => {
    let releaseProof;
    const response = new Promise(resolve => { releaseProof = resolve; });
    const {page, methods, intakes, id, key} = fixture(profile, {lose: false, proofUnavailable: () => response});
    const initial = page({countryChoice: 'granted', name: inertName});
    const pendingProof = initial.submit();
    assert.deepEqual(methods, ['receipt-recovery/proof']);
    initial.withdraw();
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(initial.choice().decision_version, deniedDecision);
    assert.equal(initial.canLoadAds(), false);
    assert.equal(intakes.length, 0);
    assert.equal(initial.store.has(key), false);
    releaseProof(false);
    await pendingProof;
    assert.equal(initial.status.dataset.state, 'success');
    assert.deepEqual(methods, ['receipt-recovery/proof', 'ad-choice', 'lead']);
    assert.equal(intakes[0].id, id);
    assert.equal(intakes[0].decision, deniedDecision);
    assert.equal(initial.store.has(key), false);
    assert.deepEqual([...measureEvents(initial), ...initial.measurement], []);
  });
}
