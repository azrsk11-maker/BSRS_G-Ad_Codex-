/* Intake only: no analytics, advertising, Web Storage or navigation. */
(function () {
  'use strict';
  const form = document.querySelector('form[data-native-form]');
  const node = document.getElementById('bsre-native-config');
  if (!form || !node) return;
  let config;
  try { config = JSON.parse(node.textContent); } catch (_) { return; }
  const button = form.querySelector('button[type="submit"]');
  const status = form.querySelector('[data-bsre-status]');
  const started = Date.now();
  let token = '', pending = false, completed = false, frozen = '', frozenFields = '', requestId = '';
  function message(text, state) { status.hidden = false; status.textContent = text; status.dataset.state = state; }
  function endpoint(value) {
    try {
      const u = new URL(value);
      const localDemo = config.mode === 'isolated-demo' && u.hostname === '127.0.0.1' && location.hostname === '127.0.0.1';
      return (u.protocol === 'https:' || localDemo && u.protocol === 'http:') && u.origin === location.origin && !u.username && !u.password && !u.search && !u.hash ? u.href : '';
    } catch (_) { return ''; }
  }
  const context = endpoint(config.context), lead = endpoint(config.lead);
  button.disabled = true;
  if (!['live', 'isolated-demo'].includes(config.mode) || !context || !lead) return;
  async function connect() {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    try {
      const r = await fetch(context, {method:'POST', credentials:'same-origin', cache:'no-store', headers:{'Content-Type':'application/json'}, body:'{}', signal:controller.signal});
      const c = await r.json();
      if (!r.ok || !/^[0-9]{10}\.[a-f0-9]{64}$/.test(c.csrf_token || '') || c.expires_in !== 7200 || c.minimum_delay_ms !== 2100 || c.measurement_eligible !== false) throw Error('Invalid context');
      await new Promise(resolve => setTimeout(resolve, 2100));
      token = c.csrf_token;
      if (!pending && !completed) button.disabled = false;
      if (!frozen && !completed) status.hidden = true;
    } catch (_) { message('The form could not connect securely. Reload this page, or contact Black Swan Real Estate by phone or WhatsApp. Your details have not been sent.', 'error'); }
    finally { clearTimeout(timeout); }
  }
  function field(name) { return String(form.elements.namedItem(name)?.value || '').trim(); }
  function checked(name) { return form.elements.namedItem(name)?.checked === true; }
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (pending || completed || !token || !form.reportValidity()) return;
    if (!checked('contact_consent') || field('website')) { message('Please check the required details and contact permission.', 'error'); return; }
    const fields = {role:'off_plan', name:field('name'), phone:field('phone'), email:field('email'), country:field('country'), area:field('area'),
      budget:field('budget'), timeline:field('timeline'), funding:field('funding'), property_type:field('property_type'), property_details:field('property_details'), authority:'',
      contact_consent:checked('contact_consent'), marketing_consent:checked('marketing_consent'), campaign:config.campaign,
      landing_page:config.mode === 'isolated-demo' ? 'https://blackswanrealestate.ae/enquire/off-plan/' : location.origin + '/enquire/off-plan/', attribution:{first:null,last:null}, website:'', started_at:started};
    const current = JSON.stringify(fields);
    if (frozen && frozenFields !== current) { message('Receipt of your earlier attempt is unconfirmed. Restore its original details to retry, or contact us to check it. Changed details have not been resent.', 'error'); return; }
    if (!frozen) {
      try { requestId = crypto.randomUUID(); } catch (_) { message('This browser cannot prepare a secure enquiry. Please contact us by phone or WhatsApp.', 'error'); return; }
      frozen = JSON.stringify({request_id:requestId, ...fields}); frozenFields = current;
    }
    pending = true; button.disabled = true;
    message('Sending your enquiry securely…', 'notice');
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 20000);
    try {
      const r = await fetch(lead, {method:'POST', credentials:'same-origin', cache:'no-store', headers:{'Content-Type':'application/json', 'X-BSRE-CSRF':token, 'X-BSRE-Consent-Decision':'none', 'X-BSRE-Consent-Retry':button.dataset.attempted ? '1' : ''}, body:frozen, signal:controller.signal});
      button.dataset.attempted = 'true';
      const result = await r.json();
      if (r.status === 403 && result.code === 'CSRF_FAILED') { await connect(); throw Error('Refreshed context; retry same request'); }
      if ([400,422].includes(r.status) && result.accepted === false && result.code === 'VALIDATION_FAILED') {
        frozen = ''; frozenFields = ''; requestId = ''; delete button.dataset.attempted;
        message('Please review the required details and contact permission, then submit again. These details were rejected before acceptance.', 'error'); return;
      }
      const uuid = '[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}';
      if (!r.ok || result.accepted !== true || !new RegExp('^BSRE-' + uuid + '$','i').test(result.lead_id || '') || !new RegExp('^evt_' + uuid + '$','i').test(result.event_id || '') || result.measurement_eligible !== false) throw Error('No durable receipt');
      completed = true; frozen = ''; frozenFields = '';
      button.textContent = 'Enquiry received';
      message('Your enquiry has been received. Reference: ' + result.lead_id + '. The team can now review your requirements. This does not confirm property availability or qualification.', 'success');
    } catch (_) {
      button.dataset.attempted = 'true';
      message('We could not confirm receipt. Please retry using the same details; the same request reference will be reused to prevent a duplicate. You can also contact us by phone or WhatsApp.', 'error');
    } finally {
      clearTimeout(timeout); pending = false; button.disabled = completed;
      status.focus();
    }
  });
  connect();
  setInterval(connect, 3600000);
}());
