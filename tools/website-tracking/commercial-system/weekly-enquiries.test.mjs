/** Exercise the reviewed enquiry section only with fabricated records and references. */
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import test from 'node:test';
import {crosswalkFixture, financeFixture, policy} from './collection-postings.fixture.mjs';
import {collectionPostingCrosswalkHash} from './collection-postings.mjs';
import {weeklyCommercialReport} from './weekly-report.mjs';

const from = '2026-10-31T20:00:00Z';
const to = '2026-11-07T20:00:00Z';
const now = '2026-11-10T20:00:00Z';
const json = value => Buffer.from(JSON.stringify(value));
const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const metrics = (accepted, genuine, employment) => ({
  durably_accepted_enquiries: accepted,
  genuine_reason_coded_enquiries: genuine,
  employment_enquiries: employment,
});
const unknownMetrics = metrics(null, null, null);

function review(fields) {
  const reviewBytes = json({
    scope: 'business', complete: true, source_ref: 'synthetic-weekly-source', approval_ref: 'synthetic-weekly-review',
    coverage_from_utc: from, coverage_to_utc: to, evidence_as_of_utc: '2026-11-09T13:00:00Z',
    reviewed_at_utc: '2026-11-09T18:00:00Z', valid_until_utc: '2026-11-11T20:00:00Z', ...fields,
  });
  return {reviewBytes, approvedReviewSha256: sha256(reviewBytes)};
}

function enquiries(accepted, classifications, reviewFields = {}) {
  const acceptedBytes = json(accepted);
  const classificationBytes = json(classifications);
  return {acceptedBytes, classificationBytes, ...review({
    schema: 'bsre-weekly-enquiry-review-v1', accepted_sha256: sha256(acceptedBytes),
    classification_sha256: sha256(classificationBytes), ...reviewFields,
  })};
}

function accepted(n, fields = {}) {
  return {
    case_key: `fixture-only-case-${n}`, accepted_event_key: `fixture-only-accepted-event-${n}`,
    accepted_at_utc: from, is_test: false, ...fields,
  };
}

function classify(row, reason_code, fields = {}) {
  return {
    case_key: row.case_key, accepted_event_key: row.accepted_event_key, reason_code,
    evidence_ref: `fixture-only-evidence-${row.case_key}`, ...fields,
  };
}

function finance() {
  const input = {...financeFixture('november'), from, to};
  const postingCrosswalk = crosswalkFixture(input);
  return {input, options: {now_utc: now, postingCrosswalk, approvedPostingCrosswalkHash: collectionPostingCrosswalkHash(postingCrosswalk)}};
}

async function report(packet) {
  const {input, options} = finance();
  return (await weeklyCommercialReport(input, policy, {...options, enquiries: packet})).weekly_enquiries;
}

function assertUnknown(section) {
  assert.equal(section.status, 'UNKNOWN');
  assert.deepEqual(section.metrics, unknownMetrics);
  assert.deepEqual(section.employment_rate, {numerator: null, denominator: null});
  assert.equal(section.reason_counts, null);
  assert.ok(!Object.hasOwn(section, 'fixture_counts'));
}

test('counts distinct accepted events and separates the three genuine reasons from employment and owner potential', async () => {
  const received = [
    accepted(1), accepted(2), accepted(3), accepted(4), accepted(5),
    accepted(6, {accepted_at_utc: '2026-11-07T19:59:59.999999Z'}), accepted(7, {is_test: true}),
  ];
  const reasons = [
    'GENUINE_QUALIFIED', 'GENUINE_NURTURE', 'GENUINE_NO_CURRENT_INVENTORY',
    'EMPLOYMENT_ENQUIRY', 'OWNER_MANDATE_POTENTIAL', 'HANDLING_FAILURE',
  ];
  const classifications = reasons.map((reason, index) => classify(received[index], reason));
  const replayedClassifications = [{...classifications[0]}, ...classifications.toReversed()];
  const section = await report(enquiries([...received, {...received[0]}], replayedClassifications));
  assert.equal(section.status, 'CALCULATED_OFFLINE_REVIEWED_EXTRACT');
  assert.deepEqual(section.metrics, metrics(6, 3, 1));
  assert.deepEqual(section.employment_rate, {numerator: 1, denominator: 6});
  assert.equal(section.reason_counts.OWNER_MANDATE_POTENTIAL, 1);
  assert.ok(!Object.hasOwn(section, 'fixture_counts'));
  const result = JSON.stringify(section);
  for (const row of [...received, ...classifications]) {
    assert.ok(!result.includes(row.case_key));
    assert.ok(!result.includes(row.accepted_event_key));
    if (row.evidence_ref) assert.ok(!result.includes(row.evidence_ref));
  }
});

test('fixture counts remain illustrative and a complete empty business week has no denominator', async () => {
  const row = accepted(1);
  const fixture = await report(enquiries([row], [classify(row, 'EMPLOYMENT_ENQUIRY')], {scope: 'fixture'}));
  assert.equal(fixture.status, 'SYNTHETIC_FIXTURE_ONLY');
  assert.deepEqual(fixture.metrics, unknownMetrics);
  assert.deepEqual(fixture.fixture_counts, metrics(1, 0, 1));
  assert.deepEqual(fixture.employment_rate, {numerator: null, denominator: null});
  assert.equal(fixture.reason_counts, null);

  const empty = await report(enquiries([accepted(2, {is_test: true})], []));
  assert.equal(empty.status, 'CALCULATED_OFFLINE_REVIEWED_EXTRACT');
  assert.deepEqual(empty.metrics, metrics(0, 0, 0));
  assert.deepEqual(empty.employment_rate, {numerator: 0, denominator: null});
});

test('holds without complete independently approved and hash-bound projections', async t => {
  const row = accepted(1);
  const choices = [classify(row, 'GENUINE_NURTURE')];
  const packet = enquiries([row], choices);
  const cases = {
    'missing evidence': {},
    'missing independent approval': {...packet, approvedReviewSha256: undefined},
    'changed review': {...packet, reviewBytes: Buffer.concat([packet.reviewBytes, Buffer.from(' ')])},
    'changed accepted projection': {...packet, acceptedBytes: json([])},
    'changed classification projection': {...packet, classificationBytes: json([])},
    'incomplete review': enquiries([row], choices, {complete: false}),
    'stale review': enquiries([row], choices, {valid_until_utc: now}),
    'future review': enquiries([row], choices, {reviewed_at_utc: '2026-11-11T00:00:00Z'}),
    'wrong coverage': enquiries([row], choices, {coverage_from_utc: '2026-11-01T20:00:00Z'}),
  };
  for (const [name, evidence] of Object.entries(cases)) {
    await t.test(name, async () => assertUnknown(await report(evidence)));
  }
});

test('holds conflicting or incomplete classification and out-of-window accepted evidence', async t => {
  const row = accepted(1);
  const other = accepted(2);
  const choice = classify(row, 'EMPLOYMENT_ENQUIRY');
  const cases = {
    'same case with conflicting accepted time': [[row, {...row, accepted_at_utc: '2026-11-01T00:00:00Z'}], [choice]],
    'same case with another accepted event': [[row, {...row, accepted_event_key: other.accepted_event_key}], [choice]],
    'same accepted event with another case': [[row, {...other, accepted_event_key: row.accepted_event_key}], [choice]],
    'missing classification': [[row, other], [choice]],
    'orphan classification': [[row], [choice, classify(other, 'GENUINE_QUALIFIED')]],
    'classification bound to wrong accepted event': [[row], [{...choice, accepted_event_key: other.accepted_event_key}]],
    'duplicate identity with conflicting reason': [[row], [choice, {...choice, reason_code: 'GENUINE_QUALIFIED'}]],
    'unsupported reason code': [[row], [{...choice, reason_code: 'EMPLOYMENT_LIKELY'}]],
    'reason code with a coercible array type': [[row], [{...choice, reason_code: ['EMPLOYMENT_ENQUIRY']}]],
    'unapproved raw accepted field': [[{...row, unexpected_field: 'fixture-only-text'}], [choice]],
    'exact exclusive end': [[{...row, accepted_at_utc: to}], [choice]],
    'before inclusive start': [[{...row, accepted_at_utc: '2026-10-31T19:59:59.999999Z'}], [choice]],
  };
  for (const [name, [received, classifications]] of Object.entries(cases)) {
    await t.test(name, async () => assertUnknown(await report(enquiries(received, classifications))));
  }
});

test('uses an immutable evidence snapshot across the asynchronous weekly report', async () => {
  const {input, options} = finance();
  const row = accepted(1);
  const packet = enquiries([row], [classify(row, 'EMPLOYMENT_ENQUIRY')]);
  const originalInput = structuredClone(input);
  const originalPacket = JSON.stringify(packet);
  const reportOptions = {...options, enquiries: packet};
  await weeklyCommercialReport(input, policy, reportOptions);
  assert.deepEqual(input, originalInput);
  assert.equal(JSON.stringify(packet), originalPacket);

  const pending = weeklyCommercialReport(input, policy, reportOptions);
  packet.acceptedBytes.fill(0);
  packet.classificationBytes.fill(0);
  packet.reviewBytes.fill(0);
  packet.approvedReviewSha256 = '0'.repeat(64);
  const result = await pending;
  assert.equal(result.weekly_enquiries.status, 'CALCULATED_OFFLINE_REVIEWED_EXTRACT');
  assert.deepEqual(result.weekly_enquiries.metrics, metrics(1, 0, 1));
  assertUnknown((await weeklyCommercialReport(input, policy, reportOptions)).weekly_enquiries);
});

test('omitting the enquiry option preserves the report and failed evidence leaves other accepted outcomes intact', async () => {
  const {input, options} = finance();
  const outcome = {
    outcome_id: '00000000-0000-4000-8000-000000000001', stage: 'mandate_signed', source_kind: 'authorized_ledger',
    source_evidence_ref: 'fixture-only-mandate', occurred_at_utc: from, recorded_at_utc: from,
    is_test: false, adjusts_outcome_id: null,
  };
  const ledgerBytes = json([outcome]);
  options.mandatesAndOffers = {ledgerBytes, ...review({
    schema: 'bsre-weekly-mandate-offer-review-v1', ledger_sha256: sha256(ledgerBytes),
  })};
  const existing = await weeklyCommercialReport(input, policy, options);
  assert.ok(!Object.hasOwn(existing, 'weekly_enquiries'));
  assert.equal(existing.totals.collected_net_revenue_minor, 190000);
  assert.equal(existing.weekly_mandates_and_offers.metrics.signed_mandates_in_window, 1);

  const {weekly_enquiries: held, ...preserved} = await weeklyCommercialReport(input, policy, {...options, enquiries: {}});
  assertUnknown(held);
  assert.deepEqual(preserved, existing);
});
