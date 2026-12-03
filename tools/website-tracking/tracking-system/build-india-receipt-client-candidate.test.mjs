import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {createHash, randomUUID} from 'node:crypto';
import {existsSync, readFileSync} from 'node:fs';
import {test} from 'node:test';
import {fileURLToPath} from 'node:url';
import {runInNewContext} from 'node:vm';
import {buildIndiaReceiptClientCandidate} from './build-india-receipt-client-candidate.mjs';

const configuredArchive = process.env.BSRE_INDIA_RECEIPT_TEST_ARCHIVE;
const archive = configuredArchive ?? fileURLToPath(new URL(
  '../../../../../withdrawal-reload-next-20261130/bsre-enquiries-0.2.35-r2-german-withdrawal-PRIVATE-REVIEW.zip', import.meta.url));
const exactArchive = {skip: !configuredArchive && !existsSync(archive) && 'Private exact Enquiries archive unavailable'};
const digest = bytes => createHash('sha256').update(bytes).digest('hex');
const origin = 'https://blackswanrealestate.ae';
const path = '/off-plan-dubai-en-in/';
const canonical = '/enquire/off-plan/';
const rest = '/wp-json/bsre/v1/';
const proofPath = rest + 'india/receipt-recovery/proof';
const statusPath = rest + 'india/receipt-recovery/status';
const leadPath = rest + 'lead';
const marker = 'BSRE_INDIA_PENDING_ENQUIRY_V1';
const bootstrap = '1781045000.' + 'a'.repeat(64);
const leadProofHeader = 'X-BSRE-India-Receipt-Proof';
const csrf = 'synthetic-native-csrf';
const fields = {name: 'TEST synthetic buyer', phone: '+971500000000', email: 'buyer@example.invalid',
  country: 'UAE', area: 'Synthetic only', budget: 'To discuss', timeline: 'Within 1 month', funding: 'To discuss',
  property_type: 'Apartment', property_details: 'Synthetic only'};

function extract(member) {
  const result = spawnSync('tar', ['-xOf', archive, `bsre-enquiries/assets/${member}`], {timeout: 10000, maxBuffer: 50000});
  if (result.error) throw result.error;
  assert.equal(result.status, 0, `Cannot read exact ${member} from the pinned release`);
  return result.stdout;
}

test('unknown source is refused without needing the private archive', () => {
  assert.throws(() => buildIndiaReceiptClientCandidate(Buffer.from('foreign')), /SOURCE_CHANGED/);
});

test('the immutable native India input derives exactly and rejects generic lead bytes', exactArchive, () => {
  assert.equal(digest(readFileSync(archive)), '8d79dc4e8c3a2b831d40ce46690ce2e2339bc1803068d046402153ea203abbea');
  const original = extract('en-IN/lead.js');
  assert.equal(digest(original), '73829d0e009b91a732abe09a8e253880169bb570914f141da508400393a40941');
  assert.equal(digest(buildIndiaReceiptClientCandidate(original)), 'c27ad2a2904fbc7b0271e9adbe6e5a9332a38cab7aa2ac17437a7fcebf0d5bc6');
  assert.throws(() => buildIndiaReceiptClientCandidate(extract('lead.js')), /SOURCE_CHANGED/);
  assert.throws(() => buildIndiaReceiptClientCandidate(Buffer.concat([original, Buffer.from('\n')])), /SOURCE_CHANGED/);
});

function choice(analytics, advertising, known = true) {
  return {known, acknowledged: known, measurement_eligible: analytics || advertising,
    notice_version: 'synthetic-notice', decision_version: 'fixture-' + [analytics, advertising, known].join('-'),
    preferences: {analytics, ad_measurement: advertising, personalization: false}};
}

function fixture({lose = true, proofUnavailable = () => false, statusHold = false, rejectFirst = false, leadRefusal = () => null} = {}) {
  const original = extract('en-IN/lead.js');
  const client = buildIndiaReceiptClientCandidate(original);
  const originalId = randomUUID();
  const proof = originalId + '.1781045000.' + 'd'.repeat(64);
  const requests = [], receipts = new Map();

  function page({flag = true, pageProof = bootstrap, where = path, endpoint = origin + leadPath,
    nativeLead = origin + leadPath, nativeContext = origin + rest + 'context', csrfHeader = 'X-BSRE-CSRF',
    role = 'off_plan', landing = canonical, blank = false, store = new Map(), blockedStorage = false,
    code = client, initialChoice = choice(false, false, false), name = fields.name} = {}) {
    const controls = {contact: !blank, valid: !blank, website: '', choice: initialChoice};
    const listeners = new Map(), handlers = new Map(), events = [], measurement = [];
    const status = {dataset: {}}, button = {dataset: {}, textContent: 'Submit'};
    const form = {dataset: {role, landingPath: landing, campaign: 'SYNTHETIC'},
      elements: {namedItem(key) {
        if (key === 'contact_consent') return {checked: controls.contact};
        if (key === 'marketing_consent') return {checked: false};
        if (key === 'website') return {value: controls.website};
        return {value: blank ? '' : key === 'name' ? name : fields[key] || ''};
      }},
      addEventListener(type, callback) { handlers.set(type, callback); },
      querySelector(selector) { return selector === '[data-bsre-status]' ? status : button; },
      reportValidity: () => controls.valid,
    };
    const document = {readyState: 'complete', referrer: '', querySelector: () => form,
      querySelectorAll: selector => selector === 'form[data-bsre-form]' ? [form] : []};
    const window = {
      location: new URL(origin + where), crypto: {randomUUID}, setTimeout, clearTimeout,
      BSREWordPress: {indiaReceiptRecovery: flag, indiaReceiptPageProof: pageProof, contextEndpoint: nativeContext, leadEndpoint: nativeLead},
      BSRELeadConfig: {endpoint, csrfToken: csrf, csrfHeader, measurementEligible: true},
      BSREConsentBridge: {permissions: () => ({analytics: controls.choice.preferences.analytics,
        advertising: controls.choice.preferences.ad_measurement}), measurementEligible: () => controls.choice.measurement_eligible,
        getSnapshot: () => controls.choice, normalizeSnapshot: snapshot => snapshot},
      sessionStorage: {
        getItem(key) { if (blockedStorage) throw Error('No session storage'); return store.get(key) ?? null; },
        setItem(key,value) { if (blockedStorage) throw Error('No session storage'); store.set(key,value); },
        removeItem(key) { if (blockedStorage) throw Error('No session storage'); store.delete(key); },
      },
      addEventListener(type, callback) { listeners.set(type, [...(listeners.get(type) ?? []), callback]); },
      dispatchEvent(event) { events.push(event); for (const callback of listeners.get(event.type) ?? []) callback(event); },
      CustomEvent: class { constructor(type, options) { this.type = type; this.detail = options.detail; } },
      async fetch(url, options) {
        const parsed = new URL(url);
        assert.equal(parsed.origin, origin);
        assert.equal(options.method, 'POST');
        assert.equal(options.credentials, 'same-origin');
        assert.equal(options.headers['X-BSRE-CSRF'], csrf);
        const value = JSON.parse(options.body);
        const request = {url: parsed.pathname, value, wire: options.body, proof: options.headers[leadProofHeader],
          retry: options.headers['X-BSRE-Consent-Retry'], decision: options.headers['X-BSRE-Consent-Decision']};
        requests.push(request);
        const response = (status, body, attributes = {}) => ({status, ok: status >= 200 && status < 300,
          url: parsed.href, redirected: false, json: async () => body, ...attributes});
        if (parsed.pathname === proofPath || parsed.pathname === statusPath) {
          assert.equal(request.proof, undefined);
          assert.equal(request.decision, 'none');
          assert.equal(request.retry, undefined);
          assert.equal(options.cache, 'no-store');
        }
        if (parsed.pathname === proofPath) {
          assert.deepEqual(value, {page_proof: bootstrap});
          const unavailable = await proofUnavailable();
          return unavailable ? response(unavailable === true ? 503 : unavailable, {})
            : response(200, {request_id: originalId, proof, expires_in: 900});
        }
        if (parsed.pathname === statusPath) {
          assert.deepEqual(value, {proof});
          const accepted = receipts.get(originalId);
          return response(200, accepted && !statusHold ? {status:'ACCEPTED', reference: accepted.lead_id} : {status:'UNCONFIRMED'});
        }
        assert.equal(parsed.pathname, leadPath);
        assert.equal(value.landing_page, origin + canonical);
        assert.equal(value.contact_consent, true);
        assert.equal(value.marketing_consent, false);
        assert(!Object.keys(value).some(key => /proof/i.test(key)) && !request.wire.includes(bootstrap) && !request.wire.includes(proof));
        if (request.proof !== undefined) assert(request.proof === proof && value.request_id === originalId);
        const refusal = leadRefusal(request);
        if (refusal) return response(...refusal);
        if (rejectFirst) {
          rejectFirst = false;
          return response(422, {accepted: false, code: 'VALIDATION_FAILED'});
        }
        if (!receipts.has(value.request_id)) receipts.set(value.request_id,
          {accepted:true, lead_id:'BSRE-' + randomUUID(), event_id:'evt_' + randomUUID(), measurement:controls.choice});
        if (lose) { lose = false; return response(503, {accepted:false}); }
        const accepted = receipts.get(value.request_id);
        return response(200, request.retry === '1' ? {...accepted, measurement: choice(false,false)} : accepted);
      },
    };
    runInNewContext(code, {window, document, URL, AbortController});
    for (const name of ['ads','ga4']) window.BSREMeasurement.connect(name, value => measurement.push({name,value}));
    return {submit: () => handlers.get('submit')?.({preventDefault() {}}), get flags() { return form.noValidate; },
      status, button, store, controls, measurement, events, canLoad: purpose => window.BSREMeasurement.canLoad(purpose),
      update(next) { controls.choice = next; window.dispatchEvent(new window.CustomEvent('bsre:consent-changed', {detail: {}})); }};
  }
  return {page, requests, receipts, originalId, proof, original};
}

const routes = requests => requests.map(call => call.url);
const eventCount = (...pages) => pages.flatMap(page => page.events.filter(event => event.type === 'bsre:measurement')).length;

test('lost acknowledgement retries the one native body and proof in the same document', exactArchive, async () => {
  const {page, requests, receipts, proof} = fixture();
  const doc = page();
  await Promise.all([doc.submit(), doc.submit()]);
  assert.deepEqual(routes(requests), [proofPath, leadPath]);
  assert.equal(doc.status.dataset.state, 'error');
  assert.deepEqual([...doc.store], [[marker, proof]]);
  await doc.submit();
  const [,first,retry] = requests;
  assert.deepEqual(routes(requests), [proofPath, leadPath, leadPath]);
  assert.equal(first.wire, retry.wire);
  assert.equal(first.proof, proof);
  assert.equal(retry.proof, proof);
  assert.equal(first.decision, retry.decision);
  assert.deepEqual([first.retry,retry.retry], [undefined,'1']);
  assert.equal(receipts.size, 1);
  assert.equal(doc.store.size, 0);
  assert.equal(doc.status.dataset.state, 'success');
  assert.equal(eventCount(doc), 0);
});

test('known first native refusals release the marker and permit a fresh document without a duplicate', exactArchive, async t => {
  for (const [status, code, retryable] of [[403, 'CSRF_FAILED', false], [413, 'PAYLOAD_TOO_LARGE', false],
    [415, 'UNSUPPORTED_MEDIA_TYPE', false], [429, 'RATE_LIMITED', true]]) {
    await t.test(code, async () => {
      let proofCalls = 0, leads = 0;
      const {page, requests, receipts} = fixture({lose: false,
        proofUnavailable: () => ++proofCalls === 1 && 403,
        leadRefusal: () => ++leads === 1 ? [status, {accepted: false, code, retryable}] : null});
      const initial = page();
      await initial.submit();
      assert.equal(initial.status.dataset.state, 'error');
      assert.deepEqual(routes(requests), [proofPath, leadPath]);
      assert.equal(receipts.size, 0);
      assert.equal(initial.store.size, 0);
      const fresh = page({store: initial.store});
      await fresh.submit();
      assert.deepEqual(routes(requests), [proofPath, leadPath, proofPath, leadPath]);
      assert.notEqual(requests[1].value.request_id, requests[3].value.request_id);
      assert.equal(receipts.size, 1);
      assert.equal(fresh.status.dataset.state, 'success');
    });
  }
});

test('a retry refusal cannot clear an earlier ambiguous India submission', exactArchive, async t => {
  for (const [status, code] of [[403, 'CSRF_FAILED'], [400, 'VALIDATION_FAILED']]) {
    await t.test(code, async () => {
      const {page, requests, receipts, proof} = fixture({
        leadRefusal: request => request.retry ? [status, {accepted: false, code, retryable: false}] : null});
      const initial = page();
      await initial.submit();
      await initial.submit();
      assert.deepEqual(routes(requests), [proofPath, leadPath, leadPath]);
      assert.equal(requests[1].wire, requests[2].wire);
      assert.deepEqual([...initial.store], [[marker, proof]]);
      assert.equal(receipts.size, 1);
      const fresh = page({store: initial.store});
      await fresh.submit();
      assert.deepEqual(routes(requests), [proofPath, leadPath, leadPath, statusPath]);
      assert.equal(receipts.size, 1);
      assert.equal(fresh.status.dataset.state, 'success');
    });
  }
});

test('unknown, redirected, or mismatched native refusals keep the pending marker', exactArchive, async () => {
  const exact = [403, {accepted: false, code: 'CSRF_FAILED', retryable: false}];
  for (const refusal of [
    [...exact, {redirected: true}],
    [...exact, {url: origin + rest + 'other'}],
    [403, {accepted: false, code: 'CSRF_FAILED', retryable: true}],
    [403, {accepted: false, code: 'UNKNOWN', retryable: false}],
    [503, {accepted: false, code: 'NOT_CONFIGURED', retryable: false}],
  ]) {
    const {page, requests, proof} = fixture({leadRefusal: () => refusal});
    const initial = page();
    await initial.submit();
    assert.deepEqual(routes(requests), [proofPath, leadPath]);
    assert.deepEqual([...initial.store], [[marker, proof]]);
  }
});

test('fresh blank granted page uses status only and never releases an earlier conversion', exactArchive, async () => {
  const {page, requests, receipts, originalId, proof} = fixture();
  const store = new Map([['BSRE_PENDING_ENQUIRY_V1','1'], ['BSRE_REGIONAL_PENDING_ENQUIRY_V1:/off-plan-dubai-en-de/','1']]);
  const original = page({store});
  await original.submit();
  assert.equal(store.get(marker), proof);
  const reload = page({store, blank:true, initialChoice:choice(false,true), name:'Synthetic buyer'});
  assert.equal(reload.canLoad('advertising'), true);
  await Promise.all([reload.submit(), reload.submit()]);
  await reload.submit();
  assert.deepEqual(routes(requests), [proofPath, leadPath, statusPath]);
  assert.equal(reload.button.textContent, 'Enquiry received');
  assert(reload.status.textContent.includes(receipts.get(originalId).lead_id));
  assert.equal(store.has(marker), false);
  assert.equal(store.get('BSRE_PENDING_ENQUIRY_V1'), '1');
  assert.equal(store.get('BSRE_REGIONAL_PENDING_ENQUIRY_V1:/off-plan-dubai-en-de/'), '1');
  assert.equal(eventCount(original,reload), 0);
  assert.deepEqual(reload.measurement, []);
});

test('missing or malformed page bootstrap keeps native unmounted intake', exactArchive, async () => {
  for (const config of [{flag:false}, {flag:'true'}, {pageProof:null}, {pageProof:'x'}, {pageProof:bootstrap+'z'},
    {nativeContext:origin + rest + 'india/context'}, {nativeLead:origin + leadPath + '?wrong=1'}]) {
    const {page, requests} = fixture({lose:false});
    const original = page(config);
    await original.submit();
    assert.deepEqual(routes(requests), [leadPath]);
    assert.equal(requests[0].proof, undefined);
    assert.equal(original.flags, undefined);
    assert.equal(original.store.size, 0);
  }
});

test('flag-off candidate and original India client submit the same ordinary body fields', exactArchive, async () => {
  const {page, original, requests} = fixture({lose:false});
  const stock = page({code:original, flag:false});
  const disabled = page({flag:false});
  await stock.submit();
  await disabled.submit();
  const unchanged = ({request_id, started_at, ...payload}) => payload;
  assert.deepEqual(routes(requests), [leadPath, leadPath]);
  assert.deepEqual(unchanged(requests[0].value), unchanged(requests[1].value));
  assert.deepEqual(requests.map(request => [request.proof,request.retry,request.decision]),
    [[undefined,undefined,'none'], [undefined,undefined,'none']]);
});

test('armed asset rejects wrong location, form, runtime endpoint or CSRF header before fetching', exactArchive, async () => {
  const {page, requests} = fixture();
  for (const config of [{where:canonical}, {where:'/off-plan-dubai-hi-in/'}, {role:'resale'}, {landing:'/enquire/resale/'},
    {endpoint:'https://foreign.invalid' + leadPath}, {endpoint:leadPath}, {endpoint:origin + leadPath + '?x=1'},
    {endpoint:origin + rest + 'offplan-country/off-plan-dubai-en-fr/lead'}, {csrfHeader:'X-WP-Nonce'}]) {
    const wrong = page(config);
    await wrong.submit();
    assert.equal(wrong.store.size, 0);
  }
  assert.deepEqual(requests, []);
});

test('missing proof leaves a reload hold marker and blocked storage keeps exact in-page retry', exactArchive, async () => {
  const missing = fixture({proofUnavailable: () => true});
  const first = missing.page();
  await first.submit();
  assert.deepEqual([...first.store], [[marker, '1']]);
  const reload = missing.page({store:first.store});
  await reload.submit();
  assert.match(reload.status.textContent, /cannot confirm receipt/);
  assert.deepEqual(routes(missing.requests), [proofPath, leadPath]);
  assert.equal(missing.requests[1].proof, undefined);

  const unavailable = fixture();
  const original = unavailable.page({blockedStorage:true});
  await original.submit();
  await original.submit();
  assert.deepEqual(routes(unavailable.requests), [proofPath, leadPath, leadPath]);
  assert.equal(unavailable.requests[1].wire, unavailable.requests[2].wire);
  assert.equal(unavailable.requests[2].proof, unavailable.proof);
  assert.equal(original.status.dataset.state, 'success');
  assert.equal(original.store.size, 0);
});

test('unconfirmed status retains its proof and cannot turn into a fresh lead', exactArchive, async () => {
  const {page, requests, proof} = fixture({statusHold:true});
  const original = page();
  await original.submit();
  const reload = page({store:original.store});
  await reload.submit();
  assert.deepEqual(routes(requests), [proofPath, leadPath, statusPath]);
  assert.equal(reload.store.get(marker), proof);
  assert.equal(reload.status.dataset.state, 'error');
  assert.equal(eventCount(original,reload), 0);
});

for (const [key, invalid] of [['valid',false], ['contact',false], ['website','auto-filled']]) {
  test(`proof latency rechecks ${key} before any lead is sent`, exactArchive, async () => {
    let release;
    const response = new Promise(resolve => { release = resolve; });
    let proofCalls = 0;
    const {page, requests, originalId} = fixture({lose:false, proofUnavailable:() => ++proofCalls === 1 ? response : true});
    const original = page();
    const allowed = original.controls[key];
    const pending = original.submit();
    original.controls[key] = invalid;
    release(false);
    await pending;
    assert.deepEqual(routes(requests), [proofPath]);
    assert.equal(original.store.size, 0);
    assert.equal(eventCount(original), 0);
    original.controls[key] = allowed;
    await original.submit();
    assert.deepEqual(routes(requests), [proofPath, proofPath, leadPath]);
    assert.notEqual(requests[2].value.request_id, originalId);
    assert.equal(requests[2].proof, undefined);
  });
}

test('explicit native preacceptance rejection clears proof and allows a corrected new request', exactArchive, async () => {
  let proofCalls = 0;
  const {page, requests, originalId, proof} = fixture({lose:false, rejectFirst:true, proofUnavailable:() => ++proofCalls > 1});
  const initial = page();
  await initial.submit();
  assert.equal(initial.status.dataset.state, 'error');
  assert.equal(initial.store.has(marker), false);
  await initial.submit();
  assert.equal(initial.status.dataset.state, 'success');
  assert.deepEqual(routes(requests), [proofPath, leadPath, proofPath, leadPath]);
  assert.equal(requests[1].value.request_id, originalId);
  assert.equal(requests[1].proof, proof);
  assert.notEqual(requests[3].value.request_id, originalId);
  assert.equal(requests[3].proof, undefined);
});

test('a normal India Ads-only acceptance retains original click context and one local Ads event', exactArchive, async () => {
  const {page, requests} = fixture({lose:false});
  const flags = choice(false,true);
  const doc = page({where:path + '?gclid=Synthetic_India_Click&utm_source=should-not-be-analytics', initialChoice:flags,
    name:'Synthetic buyer'});
  await doc.submit();
  assert.deepEqual(routes(requests), [proofPath, leadPath]);
  assert.deepEqual(requests[1].value.attribution.first.parameters, {gclid:'Synthetic_India_Click'});
  assert.equal(requests[1].decision, flags.decision_version);
  assert.equal(doc.canLoad('analytics'), false);
  assert.equal(eventCount(doc), 1);
  assert.deepEqual(doc.measurement.map(item => [item.name,item.value.event_name]), [['ads','accepted_enquiry']]);
});

test('optional analytics keeps its independent purpose and emits no Ads event', exactArchive, async () => {
  const {page, requests} = fixture({lose:false});
  const doc = page({where:path + '?gclid=Excluded_Click&utm_source=synthetic-analytics', initialChoice:choice(true,false),
    name:'Synthetic buyer'});
  await doc.submit();
  assert.deepEqual(requests[1].value.attribution.first.parameters, {utm_source:'synthetic-analytics'});
  assert.equal(doc.canLoad('advertising'), false);
  assert.equal(eventCount(doc), 1);
  assert.deepEqual(doc.measurement.map(item => [item.name,item.value.event_name]), [['ga4','generate_lead']]);
});

test('withdrawal while minting removes Ads attribution before native intake', exactArchive, async () => {
  let release;
  const response = new Promise(resolve => { release = resolve; });
  const {page, requests} = fixture({lose:false, proofUnavailable:() => response});
  const doc = page({where:path + '?gclid=Synthetic_India_Click', initialChoice:choice(false,true), name:'Synthetic buyer'});
  const pending = doc.submit();
  const denied = choice(false,false);
  doc.update(denied);
  release(false);
  await pending;
  assert.deepEqual(routes(requests), [proofPath,leadPath]);
  assert.deepEqual(requests[1].value.attribution, {first:null,last:null});
  assert.equal(requests[1].decision, denied.decision_version);
  assert.equal(eventCount(doc), 0);
});

test('withdrawal after a lost click-bearing lead prevents in-page reuse, but status can still link it', exactArchive, async () => {
  const {page, requests} = fixture();
  const first = page({where:path + '?gclid=Synthetic_India_Click', initialChoice:choice(false,true), name:'Synthetic buyer'});
  await first.submit();
  assert.equal(requests[1].value.attribution.first.parameters.gclid, 'Synthetic_India_Click');
  first.update(choice(false,false));
  await first.submit();
  assert.deepEqual(routes(requests), [proofPath,leadPath]);
  const reload = page({blank:true,store:first.store,initialChoice:choice(false,false)});
  await reload.submit();
  assert.deepEqual(routes(requests), [proofPath,leadPath,statusPath]);
  assert.equal(reload.status.dataset.state, 'success');
  assert.equal(eventCount(first,reload), 0);
});
