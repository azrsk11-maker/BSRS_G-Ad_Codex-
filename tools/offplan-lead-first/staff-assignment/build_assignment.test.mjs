import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { mkdtempSync, readFileSync, rmdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawnSync } from "node:child_process";
import { test } from "node:test";
import { fileURLToPath } from "node:url";
import { buildAssignment } from "./build_assignment.mjs";

const now = new Date("2026-12-02T10:10:00.000Z");
const script = fileURLToPath(new URL("./build_assignment.mjs", import.meta.url));

function review() {
  return {
    schema: "bsre.offplan.staff-assignment-review.v1",
    lead: {
      lead_id: "BSRE-20000000-0000-4000-8000-000000000001",
      accepted_at_utc: "2026-12-02T10:00:00.000Z", role: "off_plan", contact_consent: true,
      name: "Fictional Buyer", phone: "+971500000000", email: "", country: "United Arab Emirates",
      area: "Dubai", budget: "To discuss", timeline: "In 1–3 months", funding: "",
      property_type: "Apartment", authority: "",
    },
    review: {
      record_kind: "GENUINE_ENQUIRY", lead_status: "NEW_UNASSIGNED", contact_permission_current: true,
      assignment_unclaimed: true, reviewed_at_utc: "2026-12-02T10:05:00.000Z",
      expires_at_utc: "2026-12-02T12:00:00.000Z",
    },
  };
}

function digest(raw) {
  return createHash("sha256").update(raw).digest("hex");
}

function build(input) {
  const raw = Buffer.from(JSON.stringify(input));
  return buildAssignment(raw, digest(raw), now);
}

test("one reviewed lead becomes an exact typed assignment without a mail field", () => {
  const input = review();
  const result = build(input);
  assert.deepEqual(result.headers, [
    "assignment_id", "assignment_version", "assignment_status", "lead_id", "assigned_staff_id", "accepted_at_utc",
    "name", "phone", "email", "role", "contact_consent", "country", "area", "budget", "timeline", "funding",
    "property_type", "authority", "projected_at_utc", "expires_at_utc",
  ]);
  assert.deepEqual(result.row, [
    "ASSIGN:" + input.lead.lead_id, 1, "ACTIVE", input.lead.lead_id, "STAFF_AMIT", input.lead.accepted_at_utc,
    "Fictional Buyer", "+971500000000", "", "off_plan", true, "United Arab Emirates", "Dubai", "To discuss",
    "In 1–3 months", "", "Apartment", "", input.review.reviewed_at_utc, input.review.expires_at_utc,
  ]);
  assert.deepEqual(build(input), result);
});

test("holds tests, unresolved permissions, earlier assignments and resale", () => {
  for (const [section, field, value] of [
    ["review", "record_kind", "TEST"],
    ["review", "lead_status", "ASSIGNED"],
    ["review", "assignment_unclaimed", false],
    ["review", "contact_permission_current", false],
    ["lead", "contact_consent", "TRUE"],
    ["lead", "role", "resale"],
  ]) {
    const input = review();
    input[section][field] = value;
    assert.throws(() => build(input), /^Error: Staff assignment review required$/);
  }
});

test("rejects unreviewed bytes, expired projections and future observations", () => {
  const input = review();
  const raw = Buffer.from(JSON.stringify(input));
  assert.throws(() => buildAssignment(raw, "0".repeat(64), now), /review required/);
  assert.throws(() => buildAssignment(raw, digest(raw), new Date(input.review.expires_at_utc)), /review required/);
  assert.throws(() => buildAssignment(raw, digest(raw), new Date(input.lead.accepted_at_utc)), /review required/);
});

test("refuses extra payload data and malformed contact information", () => {
  const enriched = review();
  enriched.lead.attribution = "Fictional click marker";
  assert.throws(() => build(enriched), /review required/);
  const invalid = review();
  invalid.lead.phone = "() .. -";
  assert.throws(() => build(invalid), /review required/);
});

test("CLI writes one private file without printing contact data or replacing older files", () => {
  const folder = mkdtempSync(join(tmpdir(), "bsre-staff-assignment-test-"));
  const source = join(folder, "review.json");
  const output = join(folder, "assignment.json");
  try {
    const input = review();
    const runtimeNow = Date.now();
    input.lead.accepted_at_utc = new Date(runtimeNow - 10_000).toISOString();
    input.review.reviewed_at_utc = new Date(runtimeNow - 5_000).toISOString();
    input.review.expires_at_utc = new Date(runtimeNow + 3_600_000).toISOString();
    const raw = Buffer.from(JSON.stringify(input));
    writeFileSync(source, raw);
    const run = () => spawnSync(process.execPath, [script, source, digest(raw), output], { encoding: "utf8" });
    const result = run();
    assert.equal(result.status, 0);
    assert.equal(result.stdout.trim(), "Prepared one local staff assignment for review.");
    const generated = readFileSync(output);
    assert.deepEqual(JSON.parse(generated), buildAssignment(raw, digest(raw)));
    const second = run();
    assert.equal(second.status, 1);
    assert.doesNotMatch(second.stderr, /Fictional Buyer|971500000000/);
    assert.deepEqual(readFileSync(output), generated);
  } finally {
    rmSync(source, { force: true });
    rmSync(output, { force: true });
    rmdirSync(folder);
  }
});
