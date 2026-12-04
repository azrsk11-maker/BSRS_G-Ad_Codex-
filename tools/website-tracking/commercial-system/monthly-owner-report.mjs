/** Assemble independently reviewed monthly commercial views for the owner. */
import {monthlyCollectionLag} from './monthly-collection-lag.mjs';
import {monthlyCommercialContribution} from './monthly-contribution.mjs';
import {monthlyCohortPayback} from './monthly-cohort-payback.mjs';
import {monthlyOperatingReview, snapshotOperatingReview} from './monthly-operating-review.mjs';
import {reportDubaiMonth, reportInstantMicros} from './report.mjs';

const SECTION_NAMES = ['contribution', 'collection_lag', 'payback', 'acquisition_balance', 'attribution_gaps'];
const SEGMENT_GROUPS = new Map([
  ['residential_purchase', 'buyer_demand'], ['offplan', 'buyer_demand'], ['commercial_purchase', 'buyer_demand'],
  ['residential_rental', 'rental_demand'], ['commercial_lease', 'rental_demand'],
  ['owner_mandate_acquisition', 'listing_acquisition'],
]);
const SOURCE_GROUPS = new Map([
  ['ADS_UNMAPPED', 'ads_unmapped'], ['OTHER_SOURCE', 'other_source'], ['UNKNOWN_SOURCE', 'unknown_source'],
]);
const CONTRIBUTION_FIELDS = [
  'media_spend_minor', 'collected_net_revenue_minor', 'contribution_before_acquisition_minor',
  'nonmedia_acquisition_minor', 'post_acquisition_contribution_minor',
  'transactions_with_cash_receipts_in_window',
];
const GROUP_FIELDS = [
  'media_spend_minor', 'allocated_contribution_before_acquisition_minor',
  'allocated_cash_receipt_transaction_weight_ppm', 'first_ever_qualified_people',
];
const fields = (record, keys) => Object.fromEntries(keys.map(key => [key, record[key]]));
const held = hold => ({status: 'HELD', hold, metrics: null});
const monthPattern = /^\d{4}-(?:0[1-9]|1[0-2])$/;

function sourceGroup(row) {
  return SOURCE_GROUPS.get(row.campaign_key) ??
    (/^BSRE-C\d{4}$/.test(row.campaign_key) ? 'mapped_ads' : undefined);
}

function groupMetrics(rows, keys, groupFor, confirmedQualifications) {
  const groups = Object.fromEntries(keys.map(key => [key, Object.fromEntries(
    GROUP_FIELDS.map(field => [field, field === 'first_ever_qualified_people' && !confirmedQualifications ? null : 0n]),
  )]));
  for (const row of rows) {
    const group = groups[groupFor(row)];
    if (!group) return null;
    for (const field of GROUP_FIELDS) {
      if (group[field] === null) continue;
      const value = row[field];
      if (!Number.isSafeInteger(value)) return null;
      group[field] += BigInt(value);
    }
  }
  for (const group of Object.values(groups)) {
    for (const field of GROUP_FIELDS) {
      if (group[field] === null) continue;
      const value = Number(group[field]);
      if (!Number.isSafeInteger(value)) return null;
      group[field] = value;
    }
  }
  return groups;
}

function monthMatches(input, month) {
  try {
    return reportDubaiMonth(input).month === month;
  } catch {
    return false;
  }
}

function cohortSection(result, scope, resultMonth, requestedMonth) {
  if (result.status !== 'CALCULATED_OFFLINE_REVIEWED_COHORT') return held(result.hold);
  if (resultMonth !== requestedMonth) return held('OWNER_REPORT_MONTH_MISMATCH');
  return {
    status: 'CALCULATED', scope, month: requestedMonth,
    evidence_as_of_utc: result.evidence.evidence_as_of_utc, metrics: result.metrics,
    evidence: result.evidence,
  };
}

function contributionSections(result, month) {
  if (result.status !== 'CALCULATED_OFFLINE_NOT_RECONCILED_WITH_PROVIDER') {
    return Object.fromEntries(['contribution', 'acquisition_balance', 'attribution_gaps'].map(key =>
      [key, held(result.blockers?.[0] ?? 'OWNER_REPORT_CONTRIBUTION_UNAVAILABLE')]));
  }
  const qualification = result.qualification_evidence;
  const confirmedQualifications = qualification.method === 'EXECUTED_PINNED_LOCAL_HISTORY_AUDIT' &&
    qualification.fixture_only === false && result.exclusions.people_held_for_unresolved_history === 0;
  const classified = result.segment_report;
  const geography = classified?.collected_contribution_geography ??
    {...held('OWNER_REPORT_GEOGRAPHY_UNAVAILABLE'), rows: null, totals: null};
  const evidenceAsOf = result.collection_settlement.evidence_as_of_utc;
  const {count, ...closingEvidence} = result.transaction_close;
  const contribution = {
    status: 'CALCULATED', scope: 'CALENDAR_MONTH_SETTLED_POSTINGS', month, evidence_as_of_utc: evidenceAsOf,
    metrics: {...fields(result.totals, CONTRIBUTION_FIELDS), transactions_closed_in_window: count}, geography,
    transaction_close: closingEvidence,
    settlement_review_sha256: result.collection_settlement.review_sha256,
    classification_sha256: classified?.classification_evidence?.classification_sha256 ?? null,
  };
  const groups = classified?.status === 'CALCULATED_OFFLINE_NOT_RECONCILED_WITH_PROVIDER'
    ? groupMetrics(classified.segments, [...new Set(SEGMENT_GROUPS.values())],
      row => SEGMENT_GROUPS.get(row.segment), confirmedQualifications) : null;
  const acquisitionBalance = groups
    ? {status: 'CALCULATED', scope: 'CLASSIFIED_CALENDAR_MONTH_ACQUISITION', month, groups}
    : held(classified?.holds?.[0] ?? 'OWNER_REPORT_ACQUISITION_GROUPS_UNAVAILABLE');
  const sources = groupMetrics(result.campaigns, ['mapped_ads', ...SOURCE_GROUPS.values()], sourceGroup, confirmedQualifications);
  const attributionGaps = sources ? {
    status: 'CALCULATED', scope: 'CALENDAR_MONTH_ORIGINAL_ATTRIBUTION', month,
    sources,
    people_held_for_unresolved_history: confirmedQualifications ? 0 :
      qualification.method === 'EXECUTED_PINNED_LOCAL_HISTORY_AUDIT' && qualification.fixture_only === false
        ? result.exclusions.people_held_for_unresolved_history : null,
  } : held('OWNER_REPORT_ATTRIBUTION_GROUPS_UNAVAILABLE');
  return {contribution, acquisition_balance: acquisitionBalance, attribution_gaps: attributionGaps};
}

function reportRisks(sections) {
  const risks = [];
  if (sections.contribution.status === 'HELD') risks.push('MONTHLY_CONTRIBUTION_EVIDENCE_HELD');
  else if (sections.contribution.geography.status === 'HELD') risks.push('MONTHLY_CONTRIBUTION_GEOGRAPHY_HELD');
  if (sections.contribution.transaction_close?.status === 'HOLD') risks.push('MONTHLY_CONTRIBUTION_CLOSE_LEDGER_HELD');
  const sources = sections.attribution_gaps.sources;
  if (sources?.ads_unmapped && Object.values(sources.ads_unmapped).some(value => value !== null && value !== 0)) {
    risks.push('ADS_CAMPAIGN_MAPPING_GAP');
  }
  if (sources?.unknown_source && Object.values(sources.unknown_source).some(value => value !== null && value !== 0)) {
    risks.push('ACQUISITION_SOURCE_UNKNOWN');
  }
  if (sections.payback.metrics?.coverage_status === 'NOT_COVERED_AS_OF') risks.push('ACQUISITION_OUTLAY_UNCOVERED');
  return risks;
}

function assemble(month, sections, operating) {
  const calculated = Object.values(sections).filter(section => section.status === 'CALCULATED').length;
  const complete = calculated === SECTION_NAMES.length &&
    sections.contribution.geography.status === 'CALCULATED_OFFLINE_REVIEWED_CLASSIFICATION' &&
    sections.contribution.transaction_close.status === 'MATCHED_REVIEWED_CLOSINGS';
  return {
    status: complete ? 'CALCULATED_OFFLINE_REVIEWED_CORE' : calculated > 0 ? 'PARTIAL_OFFLINE' : 'HELD',
    month, sections, risks: reportRisks(sections),
    marginal_spending_opportunities: operating?.marginal_spending_opportunities ?? null,
    owner_decisions: operating?.owner_decisions ?? null,
    network_calls: 0, production_writes: 0,
  };
}

export async function monthlyOwnerReport({month, now_utc, contribution, collectionLag, payback, operatingReview} = {}) {
  if (typeof month !== 'string' || !monthPattern.test(month)) {
    return assemble(null, Object.fromEntries(SECTION_NAMES.map(key => [key, held('OWNER_REPORT_MONTH_REQUIRED')])));
  }
  try {
    if (typeof now_utc !== 'string' || !now_utc.endsWith('Z')) throw new Error('UTC clock required');
    reportInstantMicros(now_utc);
  } catch {
    return assemble(month, Object.fromEntries(SECTION_NAMES.map(key => [key, held('OWNER_REPORT_UTC_CLOCK_REQUIRED')])));
  }

  // Evaluate the in-memory cohorts before the Finance history reader can yield.
  let lagSection = held('OWNER_REPORT_COLLECTION_LAG_UNAVAILABLE');
  if (collectionLag != null) {
    if (monthMatches(collectionLag.input, month)) {
      const lag = monthlyCollectionLag(collectionLag.input, {...collectionLag.options, now_utc});
      lagSection = lag.status === 'CALCULATED_OFFLINE_REVIEWED_COHORT' && !lag.evidence.closing_ledger
        ? held('OWNER_REPORT_AUTHORIZED_CLOSE_LEDGER_REQUIRED')
        : cohortSection(lag, 'CLOSE_MONTH_COHORT', lag.month, month);
    } else {
      lagSection = held('OWNER_REPORT_MONTH_MISMATCH');
    }
  }
  let paybackSection = held('OWNER_REPORT_PAYBACK_UNAVAILABLE');
  if (payback != null) {
    const result = monthlyCohortPayback({...payback, now_utc});
    paybackSection = cohortSection(result, 'ACQUISITION_MONTH_COHORT', result.cohort_month, month);
  }

  const operatingSnapshot = operatingReview == null ? null : snapshotOperatingReview(operatingReview);
  let finance = {blockers: ['OWNER_REPORT_CONTRIBUTION_UNAVAILABLE']};
  if (contribution != null) {
    finance = monthMatches(contribution.input, month)
      ? await monthlyCommercialContribution(contribution.input, contribution.policy, {...contribution.options, now_utc})
      : {blockers: ['OWNER_REPORT_MONTH_MISMATCH']};
  }
  const sections = {
    ...contributionSections(finance, month), collection_lag: lagSection, payback: paybackSection,
  };
  const operating = operatingSnapshot == null ? null : monthlyOperatingReview(operatingSnapshot, {
    month, now_utc, contributionReady: sections.contribution.status === 'CALCULATED',
  });
  return assemble(month, sections, operating);
}
