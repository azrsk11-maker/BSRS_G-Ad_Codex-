import {createHash} from 'node:crypto';

// The native India alias serves en-IN/lead.js, which owns the canonical wire
// landing page and the India-specific attribution behaviour.
const sourceSha256 = '73829d0e009b91a732abe09a8e253880169bb570914f141da508400393a40941';

export function buildIndiaReceiptClientCandidate(bytes) {
  if (createHash('sha256').update(bytes).digest('hex') !== sourceSha256) {
    throw new Error('INDIA_RECEIPT_CLIENT_SOURCE_CHANGED');
  }
  let code = Buffer.from(bytes).toString('utf8');
  function replace(before, after) {
    if (code.split(before).length !== 2) throw new Error('INDIA_RECEIPT_CLIENT_ANCHOR_CHANGED');
    code = code.replace(before, after);
  }
  const contactGuard = "      if (!ROLES.has(form.dataset.role) || !checked(form, 'contact_consent')) {";
  const uuidGuard = '      try { requestId = requestId || uuid(); } catch (_) {';
  const contactStart = code.indexOf(contactGuard);
  const mintStart = code.indexOf(uuidGuard);
  if (code.split(contactGuard).length !== 2 || contactStart >= mintStart) {
    throw new Error('INDIA_RECEIPT_CLIENT_ANCHOR_CHANGED');
  }
  const contactChecks = code.slice(contactStart, mintStart).trimEnd().replace(/^/gm, '  ');
  replace('  function attachForm(form) {', String.raw`  const indiaReceiptPath = '/off-plan-dubai-en-in/';
  const indiaReceiptRest = '/wp-json/bsre/v1/india/receipt-recovery/';
  const indiaPendingKey = 'BSRE_INDIA_PENDING_ENQUIRY_V1';
  const indiaReceiptUnavailable = 'The form could not prepare a secure enquiry. Please contact us by phone or WhatsApp.';
  const indiaReceiptUnconfirmed = 'We still cannot confirm receipt of your earlier enquiry. Please contact us by phone or WhatsApp to check it before submitting again.';
  function indiaReceiptForm(form) {
    return window.location.pathname === indiaReceiptPath && form.dataset.role === 'off_plan'
      && form.dataset.landingPath === '/enquire/off-plan/';
  }
  function indiaReceiptConfig() {
    const config = window.BSREWordPress;
    return config?.indiaReceiptRecovery === true && typeof config.indiaReceiptPageProof === 'string'
      && /^[1-9][0-9]{0,10}\.[0-9a-f]{64}$/.test(config.indiaReceiptPageProof)
      && config.contextEndpoint === window.location.origin + '/wp-json/bsre/v1/context'
      && config.leadEndpoint === window.location.origin + '/wp-json/bsre/v1/lead' ? config : null;
  }
  function indiaReceiptEndpoint(form) {
    const exact = window.location.origin + '/wp-json/bsre/v1/lead';
    return indiaReceiptForm(form) && indiaReceiptConfig()
      && window.BSRELeadConfig?.endpoint === exact && safeEndpoint() === exact
      && requestHeaders(false, null)['X-BSRE-CSRF'] ? exact : '';
  }
  function validIndiaReceiptProof(value) {
    return typeof value === 'string' && /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\.[1-9][0-9]{0,10}\.[0-9a-f]{64}$/.test(value);
  }
  async function indiaReceiptRequest(form, operation, body) {
    if (!indiaReceiptEndpoint(form)) throw new Error('India receipt recovery unavailable');
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 10000);
    try {
      const response = await window.fetch(window.location.origin + indiaReceiptRest + operation,
        {method: 'POST', credentials: 'same-origin', cache: 'no-store', headers: requestHeaders(false, null),
          body: JSON.stringify(body), signal: controller.signal});
      if (!response.ok) throw new Error('India receipt recovery unavailable');
      return await response.json();
    } finally { window.clearTimeout(timeout); }
  }
  function clearIndiaReceiptMarker() {
    try { window.sessionStorage.removeItem(indiaPendingKey); } catch (_) { /* Leave the guard in place. */ }
  }
  function attachForm(form) {`);
  replace("    form.dataset.bsreInitialized = 'true';", `    const indiaRecovery = Boolean(indiaReceiptConfig());
    if (indiaRecovery && !indiaReceiptForm(form)) return;
    if (indiaRecovery) form.noValidate = true;
    form.dataset.bsreInitialized = 'true';`);
  replace("    let requestId = '';", "    let requestId = '';\n    let attemptProof = '';");
  replace('      if (!form.reportValidity()) return;', String.raw`      if (indiaRecovery) {
        if (!indiaReceiptEndpoint(form)) {
          showStatus(status, indiaReceiptUnavailable, 'error'); return;
        }
        if (!attemptBody) {
          let stored = null;
          try { stored = window.sessionStorage.getItem(indiaPendingKey); }
          catch (_) { /* Same-document intake remains usable without tab storage. */ }
          if (stored !== null) {
            if (!validIndiaReceiptProof(stored)) {
              showStatus(status, indiaReceiptUnconfirmed, 'error'); return;
            }
            pending = true; button.disabled = true;
            try {
              const result = await indiaReceiptRequest(form, 'status', {proof: stored});
              if (result?.status !== 'ACCEPTED' || typeof result.reference !== 'string'
                  || !/^[A-Za-z0-9._:-]{1,150}$/.test(result.reference)) throw new Error('Receipt unconfirmed');
              clearIndiaReceiptMarker();
              completed = true;
              button.textContent = 'Enquiry received'; button.dataset.complete = 'true';
              showStatus(status, 'Your earlier enquiry was received. Reference: ' + result.reference + '.', 'success');
            } catch (_) {
              showStatus(status, indiaReceiptUnconfirmed, 'error');
            } finally {
              pending = false;
              if (!completed) button.disabled = false;
            }
            return;
          }
        }
      }
      if (!form.reportValidity()) return;`);
  replace(uuidGuard, `      if (indiaRecovery && !attemptBody) {
        pending = true; button.disabled = true;
        requestId = '';
        attemptProof = '';
        let issued;
        try { issued = await indiaReceiptRequest(form, 'proof', {page_proof: indiaReceiptConfig()?.indiaReceiptPageProof}); }
        catch (_) { /* Intake can continue with a reload guard when proof is unavailable. */ }
        finally { pending = false; button.disabled = false; }
        if (indiaReceiptEndpoint(form) !== endpoint) {
          showStatus(status, indiaReceiptUnavailable, 'error'); return;
        }
        if (!form.reportValidity()) return;
${contactChecks}
        if (validIndiaReceiptProof(issued?.proof) && issued.request_id === issued.proof.split('.')[0]) {
          requestId = issued.request_id;
          attemptProof = issued.proof;
        }
      }
${uuidGuard}`);
  replace('        attemptBody = JSON.stringify(payload); attemptFields = currentFields;', `        if (indiaRecovery) {
          try {
            const storage = window.sessionStorage;
            if (storage.getItem(indiaPendingKey) !== null) {
              showStatus(status, indiaReceiptUnconfirmed, 'error'); return;
            }
            storage.setItem(indiaPendingKey, attemptProof || '1');
          } catch (_) { /* Reload protection needs tab storage; in-page retries keep the exact body. */ }
        }
        attemptBody = JSON.stringify(payload); attemptFields = currentFields;`);
  const lead = "        const response = await window.fetch(endpoint, { method: 'POST', headers: requestHeaders(retry, attemptPermission), credentials: 'same-origin', body: attemptBody, signal: controller.signal });";
  replace(lead, `        const headers = requestHeaders(retry, attemptPermission);
        if (indiaRecovery && attemptProof) headers['X-BSRE-India-Receipt-Proof'] = attemptProof;
        const response = await window.fetch(endpoint, { method: 'POST', headers, credentials: 'same-origin', body: attemptBody, signal: controller.signal });`);
  const validationFailure = "          if ([400, 422].includes(response.status) && result.accepted === false && result.code === 'VALIDATION_FAILED') {";
  replace(validationFailure, `          const firstNativeRefusal = indiaRecovery && !retry && response.redirected === false
            && response.url === endpoint && result?.accepted === false;
          const refusal = firstNativeRefusal ? {
            403: ['CSRF_FAILED', false, 'The secure session check stopped this enquiry. Reload the page before submitting again.'],
            413: ['PAYLOAD_TOO_LARGE', false, 'The enquiry details exceed the form limit. Shorten them before submitting again.'],
            415: ['UNSUPPORTED_MEDIA_TYPE', false, 'The secure form could not send these details. Reload the page before submitting again.'],
            429: ['RATE_LIMITED', true, 'The site is receiving too many requests. Wait before submitting again.'],
          }[response.status] : null;
          const stoppedBeforeStage = refusal && result.code === refusal[0] && result.retryable === refusal[1];
          const invalid = [400, 422].includes(response.status) && result?.accepted === false && result.code === 'VALIDATION_FAILED';
          if (stoppedBeforeStage || (invalid && (!indiaRecovery || firstNativeRefusal))) {`);
  replace("            requestId = ''; attemptBody = '';", "            if (indiaRecovery) clearIndiaReceiptMarker();\n            requestId = ''; attemptBody = '';");
  const validationMessage = "            showStatus(status, 'The service rejected these details before accepting the enquiry.";
  replace(validationMessage, `            if (stoppedBeforeStage) {
              showStatus(status, refusal[2], 'error'); return;
            }
${validationMessage}`);
  const conflictResponse = "          if (response.status === 409 && result.code === 'REQUEST_ID_CONFLICT') {";
  replace(conflictResponse, `          if (indiaRecovery && retry && invalid) {
            showStatus(status, indiaReceiptUnconfirmed, 'error'); return;
          }
${conflictResponse}`);
  replace('        completed = true;\n        attemptBody', '        if (indiaRecovery) clearIndiaReceiptMarker();\n        completed = true;\n        attemptBody');
  return code;
}
