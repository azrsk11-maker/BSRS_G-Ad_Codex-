import {createHash} from 'node:crypto';

const englishProfile = {
  source: '2f23fbcf576cda279b6ac7825ca1d34369a26ec27a45eda758654cc094342c72',
  received: 'Your earlier enquiry was received. Reference: ',
  complete: 'Enquiry received',
  unconfirmed: 'We still cannot confirm receipt of your earlier enquiry. Please contact us by phone or WhatsApp to check it before submitting again.',
  unavailable: 'The form could not prepare a secure enquiry. Please contact us by phone or WhatsApp.',
};

const profiles = new Map([
  ['de-DE', {
    source: 'ce2b24c130fcfe22dac481e10e0facffb4960e092350aa4c561ed38fef01927d',
    path: '/off-plan-dubai-de-de/',
    received: 'Ihre frühere Anfrage ist bei uns eingegangen. Referenz: ',
    complete: 'Anfrage erhalten',
    unconfirmed: 'Wir können den Eingang Ihrer früheren Anfrage noch nicht bestätigen. Bitte fragen Sie telefonisch oder per WhatsApp nach, bevor Sie eine neue Anfrage senden.',
    unavailable: 'Das Formular konnte keine sichere Übermittlung vorbereiten. Bitte kontaktieren Sie uns telefonisch oder per WhatsApp.',
  }],
  ['en-DE', {...englishProfile, path: '/off-plan-dubai-en-de/'}],
  ['en-FR', {...englishProfile, path: '/off-plan-dubai-en-fr/'}],
  ['en-TW', {...englishProfile, path: '/off-plan-dubai-en-tw/'}],
  ['fr-FR', {
    source: 'e2c8f2e2f19b6f5cbb564acb1ed1598160f123b28ed4b1d1ac52137023332ab5',
    path: '/off-plan-dubai-fr-fr/',
    received: 'Votre demande précédente a bien été reçue. Référence : ',
    complete: 'Demande reçue',
    unconfirmed: 'La réception de votre demande précédente reste à confirmer. Veuillez nous contacter par téléphone ou WhatsApp pour la vérifier avant tout nouvel envoi.',
    unavailable: 'Le formulaire ne peut pas préparer un envoi sécurisé. Veuillez nous contacter par téléphone ou WhatsApp.',
  }],
  ['zh-Hant-TW', {
    source: 'e816e2b98d6c0ac71c91d3d375a38373f77e84a8c1d40158623c306021bc8f02',
    path: '/off-plan-dubai-zh-hant-tw/',
    received: '我們已收到您先前的詢問。參考編號：',
    complete: '已收到詢問',
    unconfirmed: '我們仍無法確認是否收到您先前的詢問。請先透過電話或 WhatsApp 向我們確認，再提交新的詢問。',
    unavailable: '此表單目前無法準備安全送出。請透過電話或 WhatsApp 與我們聯絡。',
  }],
]);

export function buildRegionalReceiptClientCandidate(bytes, locale) {
  const profile = profiles.get(locale);
  if (!profile || createHash('sha256').update(bytes).digest('hex') !== profile.source) {
    throw new Error('REGIONAL_RECEIPT_CLIENT_SOURCE_CHANGED');
  }
  let code = Buffer.from(bytes).toString('utf8');
  const literal = JSON.stringify;
  function replace(before, after) {
    if (code.split(before).length !== 2) throw new Error('REGIONAL_RECEIPT_CLIENT_ANCHOR_CHANGED');
    code = code.replace(before, after);
  }
  const contactGuard = "      if (!ROLES.has(form.dataset.role) || !checked(form, 'contact_consent')) {";
  const uuidGuard = '      try { requestId = requestId || uuid(); } catch (_) {';
  const contactStart = code.indexOf(contactGuard);
  const mintStart = code.indexOf(uuidGuard);
  if (code.split(contactGuard).length !== 2 || contactStart >= mintStart) {
    throw new Error('REGIONAL_RECEIPT_CLIENT_ANCHOR_CHANGED');
  }
  const contactChecks = code.slice(contactStart, mintStart).trimEnd().replace(/^/gm, '  ');

  replace('  function attachForm(form) {', String.raw`  const regionalPath = ${literal(profile.path)};
  const regionalRest = ${literal('/wp-json/bsre/v1/offplan-country' + profile.path)};
  const pendingRegionalKey = 'BSRE_REGIONAL_PENDING_ENQUIRY_V1:' + regionalPath;
  function validRegionalProof(value) {
    return typeof value === 'string' && /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\.[1-9][0-9]{0,10}\.[0-9a-f]{64}$/.test(value);
  }
  function regionalPage() {
    return window.BSREWordPress?.regionalReceiptRecovery === true
      && window.BSREWordPress.countryOffplanPath === regionalPath && window.location.pathname === regionalPath;
  }
  function regionalEndpoint() {
    const exact = window.location.origin + regionalRest + 'lead';
    return regionalPage() && window.BSRELeadConfig?.endpoint === exact && safeEndpoint() === exact ? exact : '';
  }
  async function regionalRecoveryRequest(operation, body) {
    if (!regionalEndpoint()) throw new Error('Regional recovery unavailable');
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 10000);
    try {
      const url = window.location.origin + regionalRest + 'receipt-recovery/' + operation;
      const result = await window.fetch(url, {method: 'POST', credentials: 'same-origin', cache: 'no-store',
        headers: requestHeaders(false, null), body: JSON.stringify(body), signal: controller.signal});
      if (!result.ok) throw new Error('Regional recovery unavailable');
      return await result.json();
    } finally { window.clearTimeout(timeout); }
  }
  function clearRegionalPending() {
    try { window.sessionStorage.removeItem(pendingRegionalKey); } catch (_) { /* Leave the guard in place. */ }
  }
  function attachForm(form) {`);
  replace("    form.dataset.bsreInitialized = 'true';", `    const regionalRecovery = window.BSREWordPress?.regionalReceiptRecovery === true;
    if (regionalRecovery && !regionalPage()) return;
    if (regionalRecovery) form.noValidate = true;
    form.dataset.bsreInitialized = 'true';`);
  replace("    let requestId = '';", "    let requestId = '';\n    let attemptProof = '';");
  replace('      if (!form.reportValidity()) return;', String.raw`      if (regionalRecovery) {
        if (!regionalEndpoint()) {
          showStatus(status, ${literal(profile.unavailable)}, 'error'); return;
        }
        if (!attemptBody) {
          let stored = null;
          try { stored = window.sessionStorage.getItem(pendingRegionalKey); }
          catch (_) { /* Same-document intake remains usable without tab storage. */ }
          if (stored !== null) {
            if (!validRegionalProof(stored)) {
              showStatus(status, ${literal(profile.unconfirmed)}, 'error'); return;
            }
            pending = true; button.disabled = true;
            try {
              const result = await regionalRecoveryRequest('status', {proof: stored});
              if (result?.status !== 'ACCEPTED' || typeof result.reference !== 'string'
                  || !/^[A-Za-z0-9._:-]{1,150}$/.test(result.reference)) throw new Error('Receipt unconfirmed');
              clearRegionalPending();
              completed = true;
              button.textContent = ${literal(profile.complete)}; button.dataset.complete = 'true';
              showStatus(status, ${literal(profile.received)} + result.reference + ${literal(locale === 'zh-Hant-TW' ? '。' : '.')}, 'success');
            } catch (_) {
              showStatus(status, ${literal(profile.unconfirmed)}, 'error');
            } finally {
              pending = false;
              if (!completed) button.disabled = false;
            }
            return;
          }
        }
      }
      if (!form.reportValidity()) return;`);
  replace(uuidGuard, `      if (regionalRecovery && !attemptBody) {
        pending = true; button.disabled = true;
        requestId = '';
        attemptProof = '';
        let issued;
        try {
          issued = await regionalRecoveryRequest('proof', {});
        } catch (_) { /* Intake can continue with a reload guard when proof is unavailable. */ }
        finally { pending = false; button.disabled = false; }
        if (regionalEndpoint() !== endpoint) {
          showStatus(status, ${literal(profile.unavailable)}, 'error'); return;
        }
        if (!form.reportValidity()) return;
${contactChecks}
        if (validRegionalProof(issued?.proof) && issued.request_id === issued.proof.split('.')[0]) {
          requestId = issued.request_id;
          attemptProof = issued.proof;
        }
      }
${uuidGuard}`);
  replace('        attemptBody = JSON.stringify(payload); attemptFields = currentFields;', `        if (regionalRecovery) {
          try {
            const storage = window.sessionStorage;
            if (storage.getItem(pendingRegionalKey) !== null) {
              showStatus(status, ${literal(profile.unconfirmed)}, 'error'); return;
            }
            storage.setItem(pendingRegionalKey, attemptProof || '1');
          } catch (_) { /* Reload protection requires a tab marker; in-page retries still keep the exact body. */ }
        }
        attemptBody = JSON.stringify(payload); attemptFields = currentFields;`);
  replace("            requestId = ''; attemptBody = '';", "            if (regionalRecovery) clearRegionalPending();\n            requestId = ''; attemptBody = '';");
  replace('        completed = true;\n        attemptBody', '        if (regionalRecovery) clearRegionalPending();\n        completed = true;\n        attemptBody');
  return code;
}
