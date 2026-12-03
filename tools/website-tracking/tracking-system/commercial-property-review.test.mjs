import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {createHmac} from 'node:crypto';
import {mkdtempSync, readFileSync, rmdirSync, unlinkSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {test} from 'node:test';

import {lab} from '../../staging-lab/receiver-lab.mjs';
import {buildReceiptStatusCandidate} from './build-receipt-status-candidate.mjs';
import {buildReceiptStatusNarrowReadCandidate} from './build-receipt-status-narrow-read-candidate.mjs';
import {buildCommercialParent, buildCommercialProtocol, buildCommercialReceiver} from './build-commercial-property-review.mjs';

const fixtures = new URL('../../staging-lab/fixtures/', import.meta.url);
const protocol = readFileSync(new URL('bsre-enquiries/includes/protocol.php', fixtures));
const stock = readFileSync(new URL('receiver-v2/Code.gs', fixtures));
const current = buildReceiptStatusNarrowReadCandidate(buildReceiptStatusCandidate(stock, {quarantineInvalidAttempts:true}));
const candidate = Buffer.from(buildCommercialReceiver(current));
const propertyTypes = ['Office', 'Retail', 'Showroom', 'Warehouse', 'Industrial'];

function body(fixture, role, propertyType) {
  const choices = {
    resale: {timeline:'In 1–3 months', landing_page:'https://blackswanrealestate.ae/enquire/resale/'},
    tenant: {timeline:'Within 30 days', landing_page:'https://blackswanrealestate.ae/enquire/rent/'},
    off_plan: {timeline:'In 1–3 months', landing_page:'https://blackswanrealestate.ae/enquire/off-plan/'},
  };
  return {...fixture.payload(), ...choices[role], role, property_type:propertyType};
}

test('derivation rejects unreviewed protocol, parent and receiver bytes', () => {
  assert.throws(() => buildCommercialProtocol(Buffer.concat([protocol, Buffer.from('\n')])), /PREIMAGE_CHANGED protocol/);
  assert.throws(() => buildCommercialParent(protocol), /PREIMAGE_CHANGED parent/);
  assert.throws(() => buildCommercialReceiver(stock), /PREIMAGE_CHANGED receiver/);
});

test('receiver flag must be enabled and only the scoped roles admit commercial property types', () => {
  const fixture = lab(candidate);
  const office = body(fixture, 'resale', 'Office');
  assert.equal(fixture.post(office).code, 'VALIDATION_FAILED');
  fixture.properties.COMMERCIAL_INTAKE_ENABLED = 'True';
  assert.equal(fixture.post(office).code, 'VALIDATION_FAILED');
  assert.equal(fixture.rows.length, 1);

  fixture.properties.COMMERCIAL_INTAKE_ENABLED = 'true';
  for (const role of ['resale', 'tenant']) {
    for (const propertyType of propertyTypes) {
      const input = body(fixture, role, propertyType);
      assert.equal(fixture.post(input).accepted, true);
      const row = fixture.rows.at(-1);
      assert.equal(row[14], role);
      assert.equal(row[19], 'NEW_UNASSIGNED');
      assert.equal(row[21], 'UNREVIEWED');
      assert.equal(JSON.parse(row[5]).property_type, propertyType);
      assert.equal(row.length, 26);
    }
  }
  assert.equal(fixture.post(body(fixture, 'off_plan', 'Office')).code, 'VALIDATION_FAILED');
  assert.equal(fixture.post(body(fixture, 'resale', 'Unreviewed property type')).code, 'VALIDATION_FAILED');
  assert.equal(fixture.post(body(fixture, 'off_plan', 'Apartment')).accepted, true);
  assert.equal(fixture.rows.length, 12);
});

test('disabling intake preserves retries, lookup and a single email for a committed commercial receipt', () => {
  const fixture = lab(candidate);
  fixture.properties.COMMERCIAL_INTAKE_ENABLED = 'true';
  const enquiry = body(fixture, 'resale', 'Office');
  const accepted = fixture.post(enquiry);
  assert.equal(accepted.accepted, true);

  fixture.properties.COMMERCIAL_INTAKE_ENABLED = 'false';
  assert.deepEqual(fixture.post(enquiry), accepted);
  assert.equal(fixture.post({...enquiry, property_type:'Warehouse'}).code, 'REQUEST_ID_CONFLICT');
  assert.equal(fixture.post(body(fixture, 'tenant', 'Warehouse')).code, 'VALIDATION_FAILED');
  assert.equal(fixture.rows.length, 2);

  fixture.properties.RECEIPT_STATUS_ENABLED = 'true';
  const status = {version:1, purpose:'bsre-receipt-status-v1', request_id:enquiry.request_id, timestamp:String(Date.now())};
  status.signature = createHmac('sha256', fixture.properties.HMAC_SECRET)
    .update(`${status.purpose}\n${status.timestamp}\n${status.request_id}`).digest('hex');
  assert.deepEqual(fixture.postWire(JSON.stringify(status)), {
    status:'ACCEPTED', request_id:enquiry.request_id, lead_id:accepted.lead_id, event_id:accepted.event_id,
  });
  assert.equal(fixture.context.processLeadOutbox().sent, 1);
  assert.equal(fixture.context.processLeadOutbox().sent, 0);
  assert.equal(fixture.mail.length, 1);
  assert.ok(fixture.mail[0].body.includes('"property_type": "Office"'));
});

test('native wire validator admits the same exact labels while keeping the legacy role, landing and keys', () => {
  const root = mkdtempSync(join(tmpdir(), 'bsre-commercial-protocol-'));
  const filename = join(root, 'protocol.php');
  try {
    writeFileSync(filename, buildCommercialProtocol(protocol));
    const phpSource = `
      require $argv[1];
      $payloads = json_decode(stream_get_contents(STDIN), true, 16, JSON_THROW_ON_ERROR);
      $paths = ['resale' => '/enquire/resale/', 'rent' => '/enquire/rent/', 'off-plan' => '/enquire/off-plan/'];
      echo json_encode(array_map(fn($payload) => BSRE\\Enquiries\\validate_payload(json_encode($payload),
        'https://blackswanrealestate.ae', $paths), $payloads));`;
    const fixture = lab(stock);
    const allow = ['resale', 'tenant'].flatMap(role => propertyTypes.map(type => body(fixture, role, type)));
    allow.push(body(fixture, 'off_plan', 'Apartment'));
    const reject = [body(fixture, 'off_plan', 'Office'), body(fixture, 'resale', 'Unknown'),
      {...body(fixture, 'tenant', 'Retail'), landing_page:'https://blackswanrealestate.ae/enquire/resale/'},
      {...body(fixture, 'resale', 'Office'), commercial_qualified:true}];
    const result = spawnSync(process.env.BSRE_COMMERCIAL_TEST_PHP || 'php', ['-n', '-r', phpSource, filename], {
      input: JSON.stringify(allow.concat(reject)), encoding: 'utf8', timeout: 8000,
    });
    assert.equal(result.status, 0, result.error?.message || result.stderr || result.stdout);
    assert.deepEqual(JSON.parse(result.stdout), [...allow.map(() => true), ...reject.map(() => false)]);
  } finally {
    unlinkSync(filename);
    rmdirSync(root);
  }
});
