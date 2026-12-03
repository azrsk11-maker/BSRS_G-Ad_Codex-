/* Local source review for a published off-plan installment illustration. */
'use strict';

const {createHash} = require('node:crypto');
const {readFileSync} = require('node:fs');

const TOTAL_PERCENT_BPS = 10000;

function isRecord(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function isSourceDate(value) {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const date = new Date(value + 'T00:00:00Z');
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

function checkTrigger(trigger) {
  if (!isRecord(trigger)) throw new Error('An explicit payment trigger is required.');
  const {kind, value} = trigger;
  switch (kind) {
    case 'booking':
    case 'project_completion':
      if (value === undefined && Object.keys(trigger).length === 1) return {kind};
      break;
    case 'days_after_reservation':
    case 'construction_percent_reached': {
      const maximum = kind === 'days_after_reservation' ? 36600 : 99;
      if (Number.isInteger(value) && value > 0 && value <= maximum && Object.keys(trigger).length === 2) {
        return {kind, value};
      }
      break;
    }
  }
  throw new Error('Payment trigger is missing, unsupported or outside its stated bounds.');
}

function reviewPublishedPlan(plan) {
  if (!isRecord(plan) || Object.keys(plan).length !== 4 || plan.schema !== 'bsre-published-installments-v1'
      || typeof plan.project !== 'string' || !plan.project.trim()
      || !Array.isArray(plan.payments) || plan.payments.length < 1 || plan.payments.length > 24) {
    throw new Error('Expected one published installment illustration.');
  }
  const {url, checkedOn, issuedOn} = plan.source ?? {};
  let sourceUrl;
  try {
    sourceUrl = new URL(url);
  } catch {
    throw new Error('Record a valid HTTPS publication address.');
  }
  if (!isRecord(plan.source) || Object.keys(plan.source).length !== 3 || typeof url !== 'string'
      || sourceUrl.protocol !== 'https:' || sourceUrl.username || sourceUrl.password
      || !isSourceDate(checkedOn) || (issuedOn !== null && (!isSourceDate(issuedOn) || issuedOn > checkedOn))) {
    throw new Error('Record the publication address, readback date and known issue date.');
  }
  let cumulative = 0;
  const payments = plan.payments.map((row, index) => {
    if (!isRecord(row) || Object.keys(row).length !== 2 || !Number.isInteger(row.principalBps)
        || row.principalBps < 1 || row.principalBps > TOTAL_PERCENT_BPS) {
      throw new Error(`Payment ${index + 1} needs an exact positive share of principal.`);
    }
    const trigger = checkTrigger(row.trigger);
    cumulative += row.principalBps;
    return {
      installment: index + 1,
      principalBps: row.principalBps,
      cumulativeBps: cumulative,
      trigger,
      dueOn: null,
      amountMinor: null,
    };
  });
  if (cumulative !== TOTAL_PERCENT_BPS) throw new Error('Principal shares must total exactly 100%.');
  return {project: plan.project, source: {url, checkedOn, issuedOn}, principalBps: cumulative,
    status: 'PUBLISHED_ILLUSTRATION_ONLY', payments};
}

function readPinnedPlan(path, expectedSha) {
  if (!path || typeof expectedSha !== 'string' || !/^[a-f0-9]{64}$/.test(expectedSha)) {
    throw new Error('Pass the reviewed source file and its lowercase SHA-256.');
  }
  const raw = readFileSync(path);
  if (createHash('sha256').update(raw).digest('hex') !== expectedSha) {
    throw new Error('Published installment source does not match the reviewed bytes.');
  }
  return reviewPublishedPlan(JSON.parse(raw.toString('utf8')));
}

module.exports = {reviewPublishedPlan, readPinnedPlan};

if (require.main === module) {
  try {
    process.stdout.write(JSON.stringify(readPinnedPlan(process.argv[2], process.argv[3]), null, 2) + '\n');
  } catch (error) {
    process.stderr.write(error.message + '\n');
    process.exitCode = 1;
  }
}
