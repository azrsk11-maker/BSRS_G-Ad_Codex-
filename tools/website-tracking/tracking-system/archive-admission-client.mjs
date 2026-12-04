import {createHash} from 'node:crypto';

const inputHashes = Object.freeze({
  'assets/ar-AE/lead.js': '81ef3ba2322e37a257994d5aa0f60c3e8b867ba80181f6b6ecd9cbfc2a863f32',
  'assets/de-DE/lead.js': 'ce2b24c130fcfe22dac481e10e0facffb4960e092350aa4c561ed38fef01927d',
  'assets/en-IN/lead.js': '73829d0e009b91a732abe09a8e253880169bb570914f141da508400393a40941',
  'assets/fr-FR/lead.js': 'e2c8f2e2f19b6f5cbb564acb1ed1598160f123b28ed4b1d1ac52137023332ab5',
  'assets/hi-IN/lead.js': '1371c9932e6be7ae59da4bed297f05dfd831691c80a3ca7600ed241219010f03',
  'assets/lead.js': '2f23fbcf576cda279b6ac7825ca1d34369a26ec27a45eda758654cc094342c72',
  'assets/wordpress.js': '9de3fb930c1f865425c7ba28f63c693e4d1122ca15dec4bd5c2c1e98b72030d4',
  'assets/zh-Hant-TW/lead.js': 'e816e2b98d6c0ac71c91d3d375a38373f77e84a8c1d40158623c306021bc8f02',
});

export const archiveAdmissionClientPaths = Object.freeze(Object.keys(inputHashes));

function replaceOnce(source, anchor, replacement) {
  const index = source.indexOf(anchor);
  if (index < 0 || index !== source.lastIndexOf(anchor)) {
    throw new Error('Archive client anchor did not match exactly once: ' + anchor);
  }
  return source.slice(0, index) + replacement + source.slice(index + anchor.length);
}

const prepareAdmission = `  async function prepareAdmission(endpoint) {
    const url = new URL(endpoint);
    if (!url.pathname.endsWith('/lead')) throw new Error('Admission route unavailable');
    url.pathname = url.pathname.slice(0, -'/lead'.length) + '/admission';
    const headers = transportHeaders();
    if (Object.keys(headers).length !== 2) throw new Error('Admission CSRF unavailable');
    const controller = new AbortController();
    const timeout = window.setTimeout(function () { controller.abort(); }, 20000);
    try {
      const response = await window.fetch(url.href, {
        method: 'POST', headers: headers, credentials: 'same-origin', cache: 'no-store',
        redirect: 'error', body: '{}', signal: controller.signal
      });
      if (!response.ok) throw new Error('Admission unavailable');
      const result = await response.json();
      const id = result?.request_id;
      const proof = result?.admission;
      const serverDate = Date.parse(response.headers?.get('Date') || '');
      const now = Math.floor((Number.isFinite(serverDate) ? serverDate : Date.now()) / 1000);
      const hex = value => typeof value === 'string' && value.length === 64 && /^[a-f0-9]{64}$/.test(value);
      if (typeof id !== 'string' || id.length !== 36 || !/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/.test(id)
          || !proof || typeof proof !== 'object' || Array.isArray(proof)
          || Object.keys(proof).sort().join(',') !== 'audience,expires_at,generation,issued_at,request_id,session_hash,signature,version'
          || proof.version !== 1 || proof.request_id !== id
          || !Number.isSafeInteger(proof.issued_at) || !Number.isSafeInteger(proof.expires_at)
          || proof.issued_at <= 0 || proof.issued_at > now || proof.expires_at - proof.issued_at !== 900 || now >= proof.expires_at
          || !hex(proof.audience) || !hex(proof.generation) || !hex(proof.session_hash) || !hex(proof.signature)) {
        throw new Error('Invalid admission');
      }
      return { requestId: id, header: JSON.stringify(proof) };
    } finally {
      window.clearTimeout(timeout);
    }
  }
`;

const legacyIdLine = '      try { requestId = requestId || uuid(); } catch (_) {';
const prepareAttempt = `      let preparedAdmission = null;
      let preparedId = requestId;
      try {
        if (!attemptBody && window.BSRELeadConfig?.retentionAdmission === true) {
          const config = window.BSRELeadConfig;
          const location = window.location.href;
          const role = form.dataset.role;
          const landingPath = form.dataset.landingPath;
          lockSubmit();
          try {
            preparedAdmission = await prepareAdmission(endpoint);
            if (window.BSRELeadConfig !== config || config.retentionAdmission !== true || safeEndpoint() !== endpoint
                || window.location.href !== location || form.dataset.role !== role || form.dataset.landingPath !== landingPath
                || !form.reportValidity() || !checked(form, 'contact_consent') || valueOf(form, 'website')) {
              throw new Error('Enquiry context changed');
            }
            preparedId = preparedAdmission.requestId;
          } finally {
            unlockSubmit();
          }
        } else {
          preparedId = preparedId || uuid();
        }
      } catch (_) {`;

function transformLead(source, member) {
  const lockLines = source.match(/^      pending = true; button.disabled = true; button.textContent = [^\n]+\n      showStatus\(status, [^\n]+, 'notice'\);$/m)?.[0];
  const conflictStatus = source.match(/^          if \(response.status === 409 && result.code === 'REQUEST_ID_CONFLICT'\) \{\n            (showStatus[^\n]+)$/m)?.[1];
  if (!lockLines || !conflictStatus) throw new Error('Archive client UI anchors missing: ' + member);

  source = replaceOnce(source, lockLines, '      lockSubmit();');
  source = replaceOnce(source, '    function meaningfulStart(event) {', `    function lockSubmit() {
${lockLines}
    }
    function unlockSubmit() {
      pending = false;
      if (!completed) { button.disabled = false; button.textContent = initialButton; }
    }
    function meaningfulStart(event) {`);

  if (member === 'assets/en-IN/lead.js') {
    const routeGuard = source.match(/^      if \(window.location.pathname !== '\/off-plan-dubai-en-in\/'[^\n]+\n        showStatus[^\n]+\n      \}\n/m)?.[0];
    if (!routeGuard) throw new Error('Archive India route guard missing');
    source = replaceOnce(source, routeGuard, '');
    source = replaceOnce(source, legacyIdLine, routeGuard + prepareAttempt);
  } else {
    source = replaceOnce(source, legacyIdLine, prepareAttempt);
  }

  source = replaceOnce(source, '  function requestHeaders(retry, capture) {', prepareAdmission + '  function transportHeaders() {');
  const consentComment = '    // Deny-only sidecar; the immutable signed v1 body remains byte-identical.';
  source = replaceOnce(source, consentComment, `    return headers;
  }
  function requestHeaders(retry, capture) {
    const headers = transportHeaders();
${consentComment}`);
  source = replaceOnce(source, "    let attemptBody = '';", "    let attemptBody = '';\n    let attemptAdmission = null;");
  source = replaceOnce(source, '        request_id: requestId,', '        request_id: preparedId,');
  source = replaceOnce(source, '      const retry = Boolean(attemptBody);\n      if (!attemptBody) {', `      const retry = Boolean(attemptBody);
      if (retry && (attemptAdmission ? attemptAdmission.endpoint !== endpoint : window.BSRELeadConfig?.retentionAdmission === true)) {
        ${conflictStatus}
      }
      if (!retry) {
        requestId = preparedId;
        attemptAdmission = preparedAdmission && { endpoint: endpoint, header: preparedAdmission.header };`);
  source = replaceOnce(source,
    "        const response = await window.fetch(endpoint, { method: 'POST', headers: requestHeaders(retry, attemptPermission), credentials: 'same-origin', body: attemptBody, signal: controller.signal });",
    `        const headers = requestHeaders(retry, attemptPermission);
        // Keep the original proof for an exact receipt retry, including after expiry.
        // Only the server can distinguish that retry from a new capture.
        if (attemptAdmission) headers['X-BSRE-Admission'] = attemptAdmission.header;
        const response = await window.fetch(endpoint, { method: 'POST', headers: headers, credentials: 'same-origin', redirect: attemptAdmission ? 'error' : 'follow', body: attemptBody, signal: controller.signal });`);
  source = replaceOnce(source, "            requestId = ''; attemptBody = '';",
    "            requestId = ''; attemptAdmission = null; attemptBody = '';");
  source = replaceOnce(source, "        completed = true;\n        attemptBody = '';",
    "        completed = true;\n        attemptAdmission = null; attemptBody = '';");
  return replaceOnce(source, `        window.clearTimeout(timeout); pending = false;
        if (!completed) { button.disabled = false; button.textContent = initialButton; }`,
  `        window.clearTimeout(timeout);
        unlockSubmit();`);
}

const germanReceiptHelpers = `  const receiptPendingKey = 'BSRE_ARCHIVE_ADMISSION_PENDING_DE_V1';
  const receiptPage = '/off-plan-dubai-de-de/';
  const receiptRoute = '/wp-json/bsre/v1/offplan-country/off-plan-dubai-de-de/';
  function validReceiptToken(value) {
    return typeof value === 'string' && /^[A-Za-z0-9_-]{32,256}$/.test(value);
  }
  function receiptPageMatches() {
    return window.location.pathname === receiptPage && window.BSREWordPress?.countryOffplanPath === receiptPage;
  }
  function receiptStatusEndpoint() {
    const url = window.location.origin + receiptRoute + 'receipt-recovery/status';
    return receiptPageMatches() && window.BSRELeadConfig?.retentionAdmission === true
      && safeEndpoint() === window.location.origin + receiptRoute + 'lead'
      && window.BSREWordPress.receiptRecoveryStatusEndpoint === url ? url : '';
  }
  function readReceiptPending() {
    if (!receiptPageMatches()) return null;
    try { return window.sessionStorage.getItem(receiptPendingKey); } catch (_) { return null; }
  }
  function clearReceiptPending(marker) {
    if (marker === null) return;
    try {
      if (window.sessionStorage.getItem(receiptPendingKey) === marker) {
        window.sessionStorage.removeItem(receiptPendingKey);
      }
    } catch (_) { /* An uncleared marker still prevents a duplicate after reload. */ }
  }
`;

function transformGermanReceiptRecovery(source) {
  source = replaceOnce(source, '  async function prepareAdmission(endpoint) {',
    germanReceiptHelpers + '  async function prepareAdmission(endpoint) {');
  source = replaceOnce(source, '      return { requestId: id, header: JSON.stringify(proof) };',
    '      return { requestId: id, header: JSON.stringify(proof), receiptToken: result.receipt_recovery };');
  source = replaceOnce(source, '    function meaningfulStart(event) {', `    let recoveryChecked = false;
    let recoveryMarker = null;
    function showUnconfirmedReceipt() {
      showStatus(status, 'Wir können den Eingang Ihrer früheren Anfrage noch nicht bestätigen. Bitte fragen Sie telefonisch oder per WhatsApp nach, bevor Sie eine neue Anfrage senden.', 'error');
    }
    async function restoreReceipt() {
      if (pending || completed || attemptBody || recoveryChecked) return;
      const marker = readReceiptPending();
      if (marker === null) return;
      button.disabled = true;
      if (!window.BSRELeadConfig?.csrfToken) return; // Initial transport config is a placeholder.
      recoveryChecked = true;
      const url = receiptStatusEndpoint();
      const headers = transportHeaders();
      if (!url || !validReceiptToken(marker) || Object.keys(headers).length !== 2) {
        showUnconfirmedReceipt();
        return;
      }
      pending = true;
      showStatus(status, 'Wir prüfen den Eingang Ihrer früheren Anfrage.', 'notice');
      const controller = new AbortController();
      const timeout = window.setTimeout(() => controller.abort(), 10000);
      try {
        const response = await window.fetch(url, {
          method: 'POST', headers, credentials: 'same-origin', cache: 'no-store',
          redirect: 'error', body: JSON.stringify({ proof: marker }), signal: controller.signal
        });
        const result = response.ok ? await response.json() : null;
        if (receiptStatusEndpoint() !== url || readReceiptPending() !== marker
            || result?.status !== 'ACCEPTED' || Object.keys(result).length !== 2
            || typeof result.reference !== 'string' || !/^[A-Za-z0-9._:-]{1,150}$/.test(result.reference)) {
          showUnconfirmedReceipt();
          return;
        }
        clearReceiptPending(marker);
        completed = true;
        button.dataset.complete = 'true';
        button.textContent = 'Anfrage eingegangen';
        showStatus(status, 'Ihre frühere Anfrage ist eingegangen. Referenz: ' + result.reference + '.', 'success');
      } catch (_) {
        showUnconfirmedReceipt();
      } finally {
        window.clearTimeout(timeout);
        pending = false;
      }
    }
    function meaningfulStart(event) {
      if (!attemptBody && readReceiptPending() !== null) return;`);
  source = replaceOnce(source, '      if (pending || completed) return;\n      if (!form.reportValidity()) return;',
    `      if (pending || completed) return;
      if (!attemptBody && readReceiptPending() !== null) {
        await restoreReceipt();
        return;
      }
      if (!form.reportValidity()) return;`);
  source = replaceOnce(source, '      if (!retry) {\n        requestId = preparedId;', `      if (!retry) {
        if (receiptStatusEndpoint() && preparedAdmission) {
          if (readReceiptPending() !== null) {
            await restoreReceipt();
            return;
          }
          const token = preparedAdmission.receiptToken;
          const marker = validReceiptToken(token) ? token : 'unconfirmed';
          try {
            window.sessionStorage.setItem(receiptPendingKey, marker);
            recoveryMarker = marker;
          } catch (_) { /* Keep the same-document retry when tab storage is unavailable. */ }
        }
        requestId = preparedId;`);
  source = replaceOnce(source, "            requestId = ''; attemptAdmission = null; attemptBody = '';",
    "            clearReceiptPending(recoveryMarker); recoveryMarker = null;\n            requestId = ''; attemptAdmission = null; attemptBody = '';");
  source = replaceOnce(source, "        completed = true;\n        attemptAdmission = null;",
    "        clearReceiptPending(recoveryMarker); recoveryMarker = null;\n        completed = true;\n        attemptAdmission = null;");
  return replaceOnce(source, '    });\n    button.disabled = false;\n  }\n  function init() {',
    `    });
    button.disabled = false;
    window.addEventListener('bsre:transport-ready', restoreReceipt);
    void restoreReceipt();
  }
  function init() {`);
}

export function transformArchiveAdmissionClient(path, bytes) {
  const member = path.replace(/^bsre-enquiries\//, '');
  if (!Object.hasOwn(inputHashes, member) || !Buffer.isBuffer(bytes)
      || createHash('sha256').update(bytes).digest('hex') !== inputHashes[member]) {
    throw new Error('Unexpected archive client bytes: ' + path);
  }
  const source = bytes.toString('utf8');
  const output = member === 'assets/wordpress.js'
    ? replaceOnce(source, "csrfHeader: 'X-BSRE-CSRF', measurementEligible:",
      "csrfHeader: 'X-BSRE-CSRF', retentionAdmission: result.retention_admission === 'ENFORCED', measurementEligible:")
    : transformLead(source, member);
  return Buffer.from(output, 'utf8');
}

export function transformArchiveAdmissionReceiptClient(bytes) {
  if (!Buffer.isBuffer(bytes) || createHash('sha256').update(bytes).digest('hex') !==
      '15a3d680e1ac3275dcc08a6fa119ddc77c99ed2b74bdcb23eaba67fd1eadfdd9') {
    throw new Error('Unexpected German admission client bytes');
  }
  return Buffer.from(transformGermanReceiptRecovery(bytes.toString('utf8')), 'utf8');
}
