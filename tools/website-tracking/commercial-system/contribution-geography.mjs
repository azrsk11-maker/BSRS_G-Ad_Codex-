/** Group the existing allocated collection journal by reviewed property and audience geography. */
const EMIRATES = new Set([
  'abu_dhabi', 'ajman', 'dubai', 'fujairah', 'ras_al_khaimah', 'sharjah', 'umm_al_quwain',
  'outside_uae', 'unknown',
]);
const REGIONS = new Intl.DisplayNames('en', {type: 'region', fallback: 'none'});
export const GEOGRAPHY_FIELDS = ['property_emirate', 'audience_origin'];
const zero = () => ({collected_net_revenue_minor: 0, contribution_before_acquisition_minor: 0});
const hold = reason => ({status: 'HELD', holds: [reason], rows: null, totals: null});

function originIsValid(origin) {
  return origin === 'UNKNOWN' || (typeof origin === 'string' && /^[A-Z]{2}$/.test(origin) &&
    origin !== 'ZZ' && new Intl.Locale('und-' + origin).region === origin && REGIONS.of(origin) !== undefined);
}

function add(target, revenue, contribution) {
  target.collected_net_revenue_minor += revenue;
  target.contribution_before_acquisition_minor += contribution;
  if (!Number.isSafeInteger(target.collected_net_revenue_minor) ||
    !Number.isSafeInteger(target.contribution_before_acquisition_minor)) throw new Error('GEOGRAPHY_AGGREGATE_OVERFLOW');
}

export function buildCollectedContributionGeography(classifications, journal, segments) {
  try {
    const rows = new Map();
    const properties = new Map();
    for (const [key, unit] of journal.rows) {
      const {segment, property_emirate, audience_origin} = classifications.get(key);
      if (!unit.hasCollectionPosting) {
        if (property_emirate !== undefined || audience_origin !== undefined) return hold('GEOGRAPHY_NON_COLLECTION_UNIT');
        continue;
      }
      if (!EMIRATES.has(property_emirate) || !originIsValid(audience_origin)) {
        return hold('GEOGRAPHY_EXPLICIT_CLASSIFICATION_REQUIRED');
      }
      const transaction = unit.entity.transaction_ref;
      if (properties.has(transaction) && properties.get(transaction) !== property_emirate) {
        return hold('GEOGRAPHY_PROPERTY_EMIRATE_CONFLICT');
      }
      properties.set(transaction, property_emirate);
      const group = JSON.stringify([segment, property_emirate, audience_origin]);
      if (!rows.has(group)) rows.set(group, {segment, property_emirate, audience_origin, ...zero()});
      add(rows.get(group), unit.metrics.allocated_collected_net_revenue_minor,
        unit.metrics.allocated_contribution_before_acquisition_minor);
    }
    const grouped = [...rows].sort(([left], [right]) => left.localeCompare(right)).map(([, row]) => row);
    const totals = zero();
    const bySegment = new Map();
    for (const row of grouped) {
      if (!bySegment.has(row.segment)) bySegment.set(row.segment, zero());
      add(bySegment.get(row.segment), row.collected_net_revenue_minor, row.contribution_before_acquisition_minor);
      add(totals, row.collected_net_revenue_minor, row.contribution_before_acquisition_minor);
    }
    for (const segment of segments) {
      const sums = bySegment.get(segment.segment) ?? zero();
      if (sums.collected_net_revenue_minor !== segment.allocated_collected_net_revenue_minor ||
        sums.contribution_before_acquisition_minor !== segment.allocated_contribution_before_acquisition_minor) {
        return hold('GEOGRAPHY_SEGMENT_CONSERVATION_FAILED');
      }
    }
    return {status: 'CALCULATED_OFFLINE_REVIEWED_CLASSIFICATION', holds: [], rows: grouped, totals};
  } catch {
    return hold('GEOGRAPHY_AGGREGATE_INVALID');
  }
}
