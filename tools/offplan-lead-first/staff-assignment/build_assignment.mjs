import { createHash } from "node:crypto";
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const REVIEW_SCHEMA = "bsre.offplan.staff-assignment-review.v1";
const ROW_SCHEMA = "bsre.offplan.staff-assignment-row.v1";
const HEADERS = [
  "assignment_id", "assignment_version", "assignment_status", "lead_id", "assigned_staff_id", "accepted_at_utc",
  "name", "phone", "email", "role", "contact_consent", "country", "area", "budget", "timeline", "funding",
  "property_type", "authority", "projected_at_utc", "expires_at_utc",
];
const TEXT_FIELDS = ["name", "phone", "email", "country", "area", "budget", "timeline", "funding", "property_type", "authority"];
const REQUIRED_TEXT = new Set(["name", "phone", "country", "area", "budget", "timeline", "property_type"]);
const LEAD_FIELDS = ["lead_id", "accepted_at_utc", "role", "contact_consent", ...TEXT_FIELDS];
const REVIEW_FIELDS = [
  "record_kind", "lead_status", "contact_permission_current", "assignment_unclaimed", "reviewed_at_utc", "expires_at_utc",
];
const LEAD_ID = /^BSRE-[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/;

function requireReview(condition) {
  if (!condition) throw new Error("Staff assignment review required");
}

function exactFields(value, fields) {
  return value && typeof value === "object" && !Array.isArray(value)
    && Object.keys(value).length === fields.length && fields.every((field) => Object.hasOwn(value, field));
}

function utcTime(value) {
  requireReview(typeof value === "string");
  const time = Date.parse(value);
  requireReview(Number.isFinite(time) && new Date(time).toISOString() === value);
  return time;
}

export function buildAssignment(rawBytes, reviewedSHA256, now = new Date()) {
  requireReview(Buffer.isBuffer(rawBytes) && rawBytes.length <= 16_384 && /^[a-f0-9]{64}$/.test(reviewedSHA256)
    && createHash("sha256").update(rawBytes).digest("hex") === reviewedSHA256);
  let input;
  try {
    input = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(rawBytes));
  } catch {
    throw new Error("Staff assignment review required");
  }
  requireReview(exactFields(input, ["schema", "lead", "review"]) && input.schema === REVIEW_SCHEMA);
  const { lead, review } = input;
  requireReview(exactFields(lead, LEAD_FIELDS) && exactFields(review, REVIEW_FIELDS));
  requireReview(typeof lead.lead_id === "string" && LEAD_ID.test(lead.lead_id)
    && lead.role === "off_plan" && lead.contact_consent === true);
  requireReview(review.record_kind === "GENUINE_ENQUIRY" && review.lead_status === "NEW_UNASSIGNED"
    && review.contact_permission_current === true && review.assignment_unclaimed === true);

  const acceptedAt = utcTime(lead.accepted_at_utc);
  const reviewedAt = utcTime(review.reviewed_at_utc);
  const expiresAt = utcTime(review.expires_at_utc);
  requireReview(acceptedAt <= reviewedAt && reviewedAt <= now.getTime() && now.getTime() < expiresAt);
  for (const field of TEXT_FIELDS) {
    const value = lead[field];
    const limit = field === "email" ? 254 : 200;
    requireReview(typeof value === "string" && value.trim() === value && value.length <= limit
      && !/\p{Cc}/u.test(value) && (value !== "" || !REQUIRED_TEXT.has(field)));
  }
  const phoneDigits = lead.phone.replace(/\D/g, "").length;
  requireReview(/^[+()\d .-]{7,35}$/.test(lead.phone) && phoneDigits >= 7 && phoneDigits <= 15
    && (!lead.email || /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(lead.email)));

  const values = {
    ...lead,
    assignment_id: "ASSIGN:" + lead.lead_id,
    assignment_version: 1,
    assignment_status: "ACTIVE",
    assigned_staff_id: "STAFF_AMIT",
    projected_at_utc: review.reviewed_at_utc,
    expires_at_utc: review.expires_at_utc,
  };
  return { schema: ROW_SCHEMA, review_sha256: reviewedSHA256, headers: [...HEADERS],
    row: HEADERS.map((field) => values[field]) };
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) {
  try {
    const [reviewPath, expectedSHA256, outputPath, ...extra] = process.argv.slice(2);
    requireReview(reviewPath && expectedSHA256 && outputPath && !extra.length);
    const assignment = buildAssignment(readFileSync(reviewPath), expectedSHA256);
    writeFileSync(outputPath, JSON.stringify(assignment, null, 2) + "\n", { flag: "wx", mode: 0o600 });
    console.log("Prepared one local staff assignment for review.");
  } catch {
    console.error("Staff assignment review required. Check the reviewed input and choose a new private output file.");
    process.exitCode = 1;
  }
}
