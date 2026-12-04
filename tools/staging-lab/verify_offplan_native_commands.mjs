/** Replay exact native receipt responses through the reviewed client and inert Ads frame. */
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {runInNewContext} from 'node:vm';

const ORIGIN = 'https://blackswanrealestate.ae';
const CANONICAL = '/enquire/off-plan/';
const INDIA = '/off-plan-dubai-en-in/';
const profiles = new Map([
  [CANONICAL, 'lead'], [INDIA, 'en-IN/lead'], ['/off-plan-dubai-de-de/', 'de-DE/lead'],
  ['/off-plan-dubai-en-de/', 'lead'], ['/off-plan-dubai-en-fr/', 'lead'], ['/off-plan-dubai-en-tw/', 'lead'],
  ['/off-plan-dubai-fr-fr/', 'fr-FR/lead'], ['/off-plan-dubai-zh-hant-tw/', 'zh-Hant-TW/lead'],
]);
const intakeOnly = new Set(['/off-plan-dubai-fr-fr/', '/off-plan-dubai-zh-hant-tw/']);
const assetPins = {
  'google-measurement': '57abdda0d74465a12c8c538893b84539c551c5d8fdabe34008c040ccfd4399a3',
  'google-runtime': '55551391bd9619ed1d1c30189da8a143f76a52a5e725eabce0c1f034d5d08e15',
  lead: '2f23fbcf576cda279b6ac7825ca1d34369a26ec27a45eda758654cc094342c72',
  'en-IN/lead': '73829d0e009b91a732abe09a8e253880169bb570914f141da508400393a40941',
  'de-DE/lead': 'ce2b24c130fcfe22dac481e10e0facffb4960e092350aa4c561ed38fef01927d',
  'fr-FR/lead': 'e2c8f2e2f19b6f5cbb564acb1ed1598160f123b28ed4b1d1ac52137023332ab5',
  'zh-Hant-TW/lead': 'e816e2b98d6c0ac71c91d3d375a38373f77e84a8c1d40158623c306021bc8f02',
};
const joinedAssetPins = {
  ...assetPins,
  lead: 'bf131511b70a438d4b36517194bdab056c09c3ead87c8e3ddb6659e3fce78072',
  'en-IN/lead': 'a38eca2b0440d850f59f8a84f19693f45f7b454b839e8d6d489f8e6cbc1be5d7',
  'de-DE/lead': '322d1c9f3b26d4ead27dc331b2733cfa24d4fa6dd482ac3f91af2ff198993298',
  'fr-FR/lead': 'c7f2fa412f7cf61dc571fa4214fd92ec1305db3a647eda62ba8aaa95866d92aa',
  'zh-Hant-TW/lead': 'ca2432e8f73faeafdd25c6293113313ad135a68aa3d54bff9c629c4d899bd932',
};
const uuid = /^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/;
const privacyKeys = ['allow_ad_personalization_signals', 'allow_google_signals', 'cookie_domain', 'cookie_expires',
  'cookie_flags', 'cookie_prefix', 'cookie_update', 'page_location', 'page_referrer', 'page_title', 'send_page_view'];
const eventKeys = [...privacyKeys, 'send_to', 'transaction_id'].sort().join(',');
const rawQueryMarker = 'VM_PRIVATE_QUERY_MARKER';
const rawReferrer = 'https://external.example.invalid/do-not-export-referrer?raw=1';
const bootstrapPin = '26bf027b7e03d0897b7450d47e6e07390e5e59e0d66a4f82531d9cb8cb2b33d7';
const frameNonce = '6e18ebe2-377f-4d1c-af76-4b5598549144';
const scriptNonce = 'a'.repeat(32);
const settle = () => new Promise(resolve => setImmediate(resolve));
let diagnosticPath = 'input';
let diagnosticMode = 'input-validation';

class CheckFailure extends Error {}
function check(ok, label) { if (!ok) throw new CheckFailure(label); }
const equal = (a, b) => JSON.stringify(a) === JSON.stringify(b);
function pinnedSource(plugin, name, expected) {
  const bytes = readFileSync(join(plugin, 'assets', name + '.js'));
  check(createHash('sha256').update(bytes).digest('hex') === expected, 'Reviewed asset digest mismatch');
  return bytes.toString('utf8');
}

function element(tag) {
  return {tag, attrs: {}, dataset: {}, setAttribute(key, value) { this.attrs[key] = value; },
    remove() { this.removed = true; }};
}

function channel() {
  const first = {close() { this.closed = true; }}, second = {close() { this.closed = true; }};
  first.postMessage = data => { if (!first.closed && !second.closed) second.onmessage?.({data}); };
  second.postMessage = data => { if (!first.closed && !second.closed) first.onmessage?.({data}); };
  return [first, second];
}

function eventList() {
  const listeners = new Map();
  return {
    listen(name, action) { listeners.set(name, [...(listeners.get(name) ?? []), action]); },
    dispatch(name, event) { for (const action of listeners.get(name) ?? []) action(event); },
  };
}

function validateInput(row, joinedAdmission) {
  const {path, paid, google, transport, initial, pending, grant, active, runtime, lease_status: leaseStatus} = row;
  const country = path !== CANONICAL && path !== INDIA;
  const base = country ? '/wp-json/bsre/v1/offplan-country' + path : '/wp-json/bsre/v1/';
  check(profiles.has(path) && paid === !intakeOnly.has(path), 'Unexpected native route scope');
  check(google?.analytics_enabled === false && google?.enabled === paid && google?.advertising_enabled === paid
    && transport?.leadEndpoint === ORIGIN + base + 'lead' && Boolean(transport?.countryOffplanPath) === country
    && (!country || transport.countryOffplanPath === path) && typeof initial?.csrf_token === 'string'
    && pending?.known === false && pending?.acknowledged === false && pending?.measurement_eligible === false
    && equal(pending, initial.measurement), 'Native page or initial consent differs');
  check(row.request?.request_id
    && row.request.role === 'off_plan' && row.request.landing_page === ORIGIN + CANONICAL
    && Number.isSafeInteger(row.request.started_at) && typeof row.request.name === 'string'
    && typeof row.request.phone === 'string' && typeof row.request.email === 'string', 'Missing original synthetic request binding');
  if (joinedAdmission) {
    const {request_id: requestId} = row.request;
    const {lead_id: leadId, event_id: eventId} = row.first ?? {};
    const {request_id: admittedId, admission: proof} = row.admission_response ?? {};
    check(initial.retention_admission === 'ENFORCED' && uuid.test(requestId)
      && admittedId === requestId && proof?.request_id === requestId
      && Number.isSafeInteger(proof.issued_at) && proof.issued_at > 0,
    'Native admission does not match request');
    check(typeof leadId === 'string' && leadId.startsWith('BSRE-') && uuid.test(leadId.slice(5))
      && typeof eventId === 'string' && eventId.startsWith('evt_') && uuid.test(eventId.slice(4))
      && new Set([requestId, leadId.slice(5), eventId.slice(4)]).size === 3,
    'Native receipt identifiers are not distinct UUIDs');
  } else {
    check(row.first?.event_id === 'evt_' + row.request.request_id, 'Missing original synthetic request binding');
  }
  if (!paid) {
    check(grant == null && active == null && runtime == null && leaseStatus == null, 'Intake-only route has optional configuration');
  } else {
    check(grant?.known === true && grant?.acknowledged === true && grant?.measurement_eligible === true
      && grant.preferences.ad_measurement === true && grant.preferences.analytics === false
      && grant.preferences.personalization === false && active?.decision_version === grant.decision_version
      && equal(active.preferences, grant.preferences) && active.measurement_eligible === true
      && runtime?.purpose === 'advertising' && runtime.origin === ORIGIN && runtime.measurement_id === ''
      && runtime.status_endpoint === google.status_endpoint && runtime.config_version === google.config_version
      && (country ? runtime.country_path === path && google.country_path === path : runtime.country_path === undefined)
      && (path !== INDIA || google.offplan_india_bound === true)
      && leaseStatus?.ok === true && leaseStatus.enabled === true && leaseStatus.purpose === 'advertising'
      && leaseStatus.config_version === runtime.config_version && leaseStatus.lease_seconds === 30
      && typeof row.bootstrap === 'string' && createHash('sha256').update(row.bootstrap).digest('hex') === bootstrapPin,
    'Native advertising grant or lease differs');
  }
  const marked = row.retry ?? row.marked;
  const receipts = [row.first, ...(!joinedAdmission || marked != null ? [marked] : []),
    ...(row.unmarked ? [row.unmarked] : [])];
  for (const receipt of receipts) {
    const eligible = receipt === row.first && paid;
    check(receipt?.accepted === true && typeof receipt.lead_id === 'string' && receipt.lead_id === row.first.lead_id
      && typeof receipt.event_id === 'string' && /^evt_[a-f0-9-]{36}$/.test(receipt.event_id)
      && receipt.event_id === row.first.event_id && receipt.measurement_eligible === eligible
      && receipt.measurement?.measurement_eligible === eligible
      && receipt.measurement.preferences.ad_measurement === eligible && receipt.measurement.preferences.analytics === false
      && receipt.measurement.preferences.personalization === false, 'Exact native receipt or retry evidence differs');
  }
  return {country, base};
}

async function replay(row, sources, receipt, repeatInSameRuntime, joinedAdmission) {
  const {path, paid, google, tracking, transport, initial, pending, active, runtime, request, lease_status: leaseStatus} = row;
  const country = Boolean(transport.countryOffplanPath);
  const formRequest = request.request_id;
  const admissionResponse = joinedAdmission ? row.admission_response : null;
  const admissionEndpoint = transport.leadEndpoint.replace(/\/lead$/, '/admission');
  const location = new URL(ORIGIN + path + '?local-fixture=' + rawQueryMarker + '#local-fixture');
  const parentEvents = eventList(), childEvents = eventList();
  const frames = [], loaderStubs = [], localCalls = [];
  const storage = new Map(), cookies = new Map();
  let snapshot = pending;
  let submitting = false;
  let attaching = true;
  let transportFault;
  let form;
  const runtimeExpires = paid ? Number(runtime.lease_token.split('|')[1]) * 1_000 : null;
  const statusExpires = paid ? Number(leaseStatus.lease_token.split('|')[1]) * 1_000 : null;
  const validityClock = paid ? row.observed_at_ms : request.started_at;
  check(Number.isSafeInteger(validityClock) && (!paid || runtimeExpires > validityClock && statusExpires > validityClock
    && runtimeExpires - validityClock <= 121_000 && statusExpires - validityClock <= 121_000),
  'Native historical lease clock cannot be replayed');
  class FixtureDate extends Date {
    constructor(...args) { super(...(args.length ? args : [FixtureDate.now()])); }
    static now() { return attaching ? request.started_at : validityClock; }
  }
  class CustomEvent { constructor(type, options) { this.type = type; this.detail = options?.detail; } }
  const parentPeer = {postMessage(data, target) {
    check(target === ORIGIN, 'Runtime escaped the first-party origin');
    parentEvents.dispatch('message', {origin: 'null', source: childPeer, data});
  }};
  const childPeer = {postMessage(data, target, ports) {
    check(target === '*' && data.page_path === (country ? path : CANONICAL)
      && data.referrer_origin === '' && data.page_view === false && ports.length === 1,
    'Opaque frame init carried unexpected page or referrer data');
    childEvents.dispatch('message', {origin: ORIGIN, source: parentPeer, data, ports});
  }};
  const parentDocument = {
    readyState: 'complete', referrer: country ? rawReferrer : '',
    querySelector: selector => selector === 'form[data-bsre-form]' ? form : null,
    querySelectorAll: selector => selector === 'form[data-bsre-form]' ? [form] : [],
    body: {appendChild: frame => frames.push(frame)},
    createElement: tag => Object.assign(element(tag), tag === 'iframe' ? {contentWindow: childPeer} : {}),
    get cookie() { return [...cookies].map(([key, value]) => key + '=' + value).join('; '); },
    set cookie(value) {
      const [pair, ...attributes] = value.split(';');
      const [name, content] = pair.split('=');
      if (attributes.some(attribute => /^\s*Max-Age=0$/i.test(attribute))) cookies.delete(name);
      else cookies.set(name, content);
    },
  };
  const receiveLocal = (url, options) => {
    check(options.method === 'POST' && options.credentials === 'same-origin', 'Unexpected inert local method');
    const body = JSON.parse(options.body);
    if (joinedAdmission && url === admissionEndpoint) {
      check(submitting && equal(body, {}) && options.redirect === 'error' && options.cache === 'no-store'
        && Object.keys(options.headers).sort().join(',') === 'Content-Type,X-BSRE-CSRF'
        && options.headers['Content-Type'] === 'application/json' && options.headers['X-BSRE-CSRF'] === initial.csrf_token,
      'Inert admission request is outside original scope');
      localCalls.push('admission');
      // Replay the native issuance instant instead of using the later VM/lease clock.
      const date = new Date(admissionResponse.admission.issued_at * 1_000).toUTCString();
      return {ok: true, headers: {get: key => key === 'Date' ? date : null}, json: async () => admissionResponse};
    }
    if (paid && url === google.status_endpoint) {
      check(equal(body, {purpose: 'advertising', config_version: runtime.config_version, lease_token: runtime.lease_token}),
        'Inert lease request differs from native lease');
      check(!joinedAdmission || !Object.hasOwn(options.headers, 'X-BSRE-Admission'), 'Admission proof reached runtime status');
      localCalls.push('status');
      return {ok: true, json: async () => leaseStatus};
    }
    check(submitting && url === transport.leadEndpoint && body.request_id === formRequest
      && body.role === request.role && body.landing_page === request.landing_page
      && options.headers['X-BSRE-CSRF'] === initial.csrf_token
      && options.headers['X-BSRE-Consent-Decision'] === (paid ? active.decision_version : 'none'),
    'Inert lead request does not match the exact native receipt scope');
    if (joinedAdmission) {
      check(options.redirect === 'error' && !Object.hasOwn(body, 'admission')
        && options.headers['X-BSRE-Admission'] === JSON.stringify(admissionResponse.admission),
      'Native admission proof was not bound to the lead header');
    }
    const {campaign, attribution, ...formBody} = body;
    const {campaign: nativeCampaign, attribution: nativeAttribution, ...nativeBody} = request;
    const dataKeys = value => Object.keys(value).sort().join(',');
    check(dataKeys(formBody) === dataKeys(nativeBody) && Object.keys(formBody).every(key => equal(formBody[key], nativeBody[key]))
      && campaign === (nativeCampaign || 'Service enquiry') && nativeAttribution.first === null && nativeAttribution.last === null
      && dataKeys(attribution) === 'first,last'
      && Object.values(attribution).every(touch => touch === null || (!country && paid && touch.landing_page === ORIGIN + path
          && touch.referrer === '' && Object.keys(touch.parameters).length === 0)),
    'Inert lead form semantics differ from the supplied synthetic request');
    localCalls.push('lead');
    return {ok: true, json: async () => receipt};
  };
  const localFetch = async (url, options) => {
    try { return receiveLocal(url, options); }
    catch (error) { transportFault = error; throw error; }
  };
  const config = {endpoint: transport.leadEndpoint, csrfToken: initial.csrf_token, csrfHeader: 'X-BSRE-CSRF',
    measurementEligible: !country && initial.measurement_eligible === true,
    retentionAdmission: joinedAdmission && initial.retention_admission === 'ENFORCED'};
  const parentWindow = {
    location, BSREWordPress: transport, BSREGoogleConfig: google, BSRETrackingConfig: tracking, BSRELeadConfig: config,
    BSREConsentBridge: {
      getSnapshot: () => snapshot, normalizeSnapshot: value => value,
      permissions: () => ({analytics: snapshot.preferences.analytics, advertising: snapshot.preferences.ad_measurement}),
      measurementEligible: () => snapshot.measurement_eligible === true,
    },
    crypto: {randomUUID: () => submitting ? formRequest : frameNonce},
    sessionStorage: {getItem: key => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value),
      removeItem: key => storage.delete(key)},
    MessageChannel: function () { [this.port1, this.port2] = channel(); },
    addEventListener: parentEvents.listen, dispatchEvent: event => parentEvents.dispatch(event.type, event),
    setTimeout: () => 1, clearTimeout() {}, fetch: localFetch, CustomEvent,
  };
  function newForm() {
    const status = element('div'), button = element('button'), handlers = new Map();
    return {
      dataset: {role: 'off_plan', landingPath: CANONICAL, campaign: request.campaign}, status, button, handlers,
      elements: {namedItem: name => ({value: request[name] ?? '', checked: request[name] === true})},
      reportValidity: () => true,
      querySelector: selector => selector === '[data-bsre-status]' ? status : button,
      addEventListener: (name, handler) => handlers.set(name, handler),
    };
  }
  form = newForm();
  const parentContext = {window: parentWindow, document: parentDocument, location, URL, AbortController, CustomEvent, Date: FixtureDate};
  runInNewContext(sources[profiles.get(path)], parentContext, {timeout: 500});
  attaching = false;
  runInNewContext(sources['google-measurement'], parentContext, {timeout: 500});
  check(frames.length === 0 && localCalls.length === 0, 'Initial denial opened an optional frame');

  let childWindow;
  if (paid) {
    snapshot = active;
    // Reflect the native country consent bridge's acknowledgement without replaying a choice POST.
    if (country) config.measurementEligible = active.measurement_eligible === true;
    parentWindow.dispatchEvent(new CustomEvent('bsre:consent-changed'));
    const runtimeURL = google.runtime_endpoint + '?purpose=advertising&scope=off-plan';
    check(frames.length === 1 && frames[0].src === runtimeURL && frames[0].attrs.sandbox === 'allow-scripts'
      && frames[0].referrerPolicy === 'origin', 'Unexpected optional frame count or URL');
    const childLocation = new URL(runtimeURL);
    const node = {textContent: JSON.stringify(runtime), remove() { this.removed = true; }};
    const childDocument = {
      referrer: rawReferrer, currentScript: {nonce: scriptNonce},
      getElementById: id => id === 'bsre-runtime-config' ? node : null, createElement: element,
      head: {appendChild: script => loaderStubs.push(script)},
    };
    childWindow = {origin: 'null', location: childLocation, parent: parentPeer, addEventListener: childEvents.listen,
      setTimeout: () => 1, clearTimeout() {}, setInterval: () => 2, clearInterval() {}};
    const childContext = {window: childWindow, document: childDocument, location: childLocation, URL, AbortController, Date: FixtureDate};
    runInNewContext(sources['google-runtime'], childContext, {timeout: 500});
    await settle();
    if (transportFault) throw transportFault;
    check(node.removed && localCalls.join(',') === 'status' && loaderStubs.length === 1,
      'The exact runtime did not create the inert GTM loader');
    runInNewContext(row.bootstrap, childContext, {timeout: 500});
    check(loaderStubs.length === 2, 'Exact Workspace 2 bootstrap did not activate the inert SDK');
    check(equal(loaderStubs.map(script => script.src), [
      'https://www.googletagmanager.com/gtm.js?id=' + runtime.gtm_id,
      'https://www.googletagmanager.com/gtag/js?id=' + runtime.ads_send_to.split('/')[0],
    ]) && loaderStubs.every(script => script.nonce === scriptNonce && script.referrerPolicy === 'no-referrer'),
    'Unexpected inert provider loader');
    loaderStubs[1].onload();
    check(parentWindow.BSREGoogle.active('advertising') && !parentWindow.BSREGoogle.active('analytics')
      && childWindow['ga-disable-G-5LSDD336PQ'] === true && childWindow['ga-disable-G-W01P9W3NWE'] === true,
    'Only advertising may become active');
  }

  async function submit() {
    submitting = true;
    try {
      await form.handlers.get('submit')({preventDefault() {}});
    } finally {
      submitting = false;
    }
    if (transportFault) throw transportFault;
    check(form.button.dataset.complete === 'true' && form.status.dataset.state === 'success',
      'Exact lead script did not accept the supplied native receipt');
  }

  const expected = paid && receipt === row.first ? 1 : 0;
  await submit();
  if (repeatInSameRuntime) {
    if (joinedAdmission) {
      const beforeRepeat = Array.from(childWindow?.dataLayer ?? []).filter(command => command[0] === 'event');
      check(beforeRepeat.length === expected, 'First native receipt produced an unexpected command count');
    }
    form = newForm();
    attaching = true;
    parentWindow.BSRELead.init();
    attaching = false;
    await submit();
  }
  check(localCalls.filter(call => call === 'lead').length === (repeatInSameRuntime ? 2 : 1), 'Unexpected inert lead call count');
  if (joinedAdmission) {
    const expectedCalls = repeatInSameRuntime ? ['admission', 'lead', 'admission', 'lead'] : ['admission', 'lead'];
    check(equal(localCalls.filter(call => call !== 'status'), expectedCalls), 'Inert admission and lead calls were out of order');
  }
  const commands = Array.from(childWindow?.dataLayer ?? [], row => row[0] ? Array.from(row) : row);
  const events = commands.filter(command => command[0] === 'event');
  check(events.length === expected && events.every(event => event[1] === 'conversion'), 'Unexpected inert event count or destination');
  if (paid) {
    const officialLocation = ORIGIN + (country ? path : CANONICAL);
    const configs = commands.filter(command => command[0] === 'config');
    const privacy = data => data.page_location === officialLocation && data.page_referrer === ''
      && data.page_title === 'Black Swan Real Estate Enquiries' && data.send_page_view === false
      && data.allow_ad_personalization_signals === false && data.allow_google_signals === false
      && data.cookie_prefix === runtime.cookie_prefix && data.cookie_expires === 0 && data.cookie_update === false
      && data.cookie_domain === 'none' && data.cookie_flags === 'SameSite=Strict;Secure';
    check(configs.length === 1 && configs[0][1] === runtime.ads_send_to.split('/')[0]
      && Object.keys(configs[0][2]).sort().join(',') === privacyKeys.sort().join(',') && privacy(configs[0][2]),
    'Unexpected Ads setup command');
    for (const [_, action, data] of events) {
      check(action === 'conversion' && Object.keys(data).sort().join(',') === eventKeys && privacy(data)
        && data.send_to === runtime.ads_send_to && data.transaction_id === receipt.event_id,
      'Ads command did not use the exact native receipt and scrubbed fields');
    }
  } else {
    check(frames.length === 0 && loaderStubs.length === 0 && commands.length === 0, 'Intake-only route constructed an optional frame or command');
  }
  const inspectedCommands = joinedAdmission ? JSON.stringify(commands)
    : JSON.stringify(commands, (key, value) => key === 'transaction_id' ? undefined : value);
  const privateValues = [request.name, request.phone, request.email, request.property_details, rawQueryMarker, 'external.example.invalid', formRequest,
    receipt.lead_id, initial.csrf_token, initial.ad_choice_csrf_token, runtime?.lease_token, leaseStatus?.lease_token,
    active?.decision_version, admissionResponse?.admission.signature, admissionResponse?.admission.session_hash,
    admissionResponse?.receipt_recovery].filter(Boolean);
  check(privateValues.every(value => !inspectedCommands.includes(value)), 'Inert commands carried private form, page, referrer or token data');
  check(commands.filter(row => row[0] === 'consent').every(row => row[2].analytics_storage === 'denied'
      && row[2].ad_personalization === 'denied'), 'An inert command granted Analytics or personalization');
  return {commands: events.length, loaders: loaderStubs.length};
}

try {
  const joinedAdmission = process.argv[3] === '--joined-admission';
  check(process.argv.length === (joinedAdmission ? 4 : 3), 'Pass the verified local plugin directory');
  const input = readFileSync(0, 'utf8');
  check(input.length > 0 && input.length < 256_000, 'Unexpected private native receipt input size');
  const rows = JSON.parse(input);
  check(Array.isArray(rows) && rows.length === profiles.size
    && new Set(rows.map(row => row.path)).size === profiles.size, 'Expected exactly eight distinct native cases');
  const pins = joinedAdmission ? joinedAssetPins : assetPins;
  const sources = Object.fromEntries(Object.entries(pins).map(([name, pin]) => [name, pinnedSource(process.argv[2], name, pin)]));
  const results = {};
  for (const row of rows) {
    diagnosticPath = profiles.has(row?.path) ? row.path : 'input';
    diagnosticMode = 'validate-native-evidence';
    validateInput(row, joinedAdmission);
    diagnosticMode = 'first-and-same-runtime-repeat';
    const first = await replay(row, sources, row.first, true, joinedAdmission);
    diagnosticMode = 'fresh-marked-retry';
    const marked = row.retry ?? row.marked;
    const freshRetry = marked == null ? null : await replay(row, sources, marked, false, joinedAdmission);
    diagnosticMode = 'fresh-unmarked-retry';
    const freshUnmarked = row.unmarked ? await replay(row, sources, row.unmarked, false, joinedAdmission) : null;
    results[row.path] = {paid: row.paid, ads_conversion_commands: first.commands, same_runtime_extra_commands: 0,
      fresh_marked_retry_commands: freshRetry?.commands ?? 0, fresh_unmarked_retry_commands: freshUnmarked?.commands ?? 0,
      ...(joinedAdmission ? {fresh_marked_retry_tested: freshRetry !== null} : {}),
      fresh_unmarked_retry_tested: freshUnmarked !== null,
      inert_loader_requests: first.loaders + (freshRetry?.loaders ?? 0) + (freshUnmarked?.loaders ?? 0),
      analytics_commands: 0, private_fields_absent: true};
  }
  console.log(JSON.stringify({status: 'MATCHED_LOCAL_NATIVE_RECEIPT_COMMANDS', routes: results, provider_transmissions: 0}));
} catch (error) {
  const code = error instanceof CheckFailure ? error.message.toUpperCase().replaceAll(/[^A-Z0-9]+/g, '_').slice(0, 60)
    : error instanceof SyntaxError ? 'VM_SYNTAX_ERROR' : 'VM_EXECUTION_ERROR';
  console.error(JSON.stringify({path: diagnosticPath, mode: diagnosticMode, code}));
  process.exitCode = 1;
}
