"""Synthetic shared-intake regression without a private plugin archive."""

from pathlib import Path
from runpy import run_path
import os
import subprocess
import unittest


BUILD = run_path(str(Path(__file__).with_name("build-shared-receipt-retry-review.py")))

FIXTURE = rb"""<?php
declare(strict_types=1);

final class WP_REST_Request {
    public function __construct(public string $raw, private ?string $retry = null) {}
    public function get_header(string $name): ?string {
        return $name === 'x-bsre-consent-retry' ? $this->retry : 'synthetic-decision';
    }
}

final class FixtureStore {
    public array $rows = [];
    public bool $includeLinkState = true;
    public function link(string $id, string $fingerprint, string $lead, string $event): array {
        $row = &$this->rows[$id];
        check($row['fingerprint'] === $fingerprint, 'fingerprint identity');
        check($row['lead_id'] === '' || ($row['lead_id'] === $lead && $row['event_id'] === $event), 'receipt identity');
        $accepted = $row['state'] === 'ACCEPTED';
        $row['state'] = 'ACCEPTED';
        $row['lead_id'] = $lead;
        $row['event_id'] = $event;
        return $this->includeLinkState ? $row + ['was_already_accepted' => $accepted] : $row;
    }
}

function check(bool $ok, string $label): void {
    if (!$ok) throw new RuntimeException($label);
}

function consent_request_is_retry(WP_REST_Request $request): bool {
    $value = $request->get_header('x-bsre-consent-retry');
    return is_string($value) && $value !== '';
}

function consent_stage_submission(string $raw, bool $retry, $repository, ?string $decision): array {
    $store = $GLOBALS['fixture'];
    $id = json_decode($raw, true, 4, JSON_THROW_ON_ERROR)['request_id'];
    $fingerprint = hash('sha256', $raw);
    $store->rows[$id] ??= [
        'request_id' => $id, 'fingerprint' => $fingerprint, 'state' => 'STAGED',
        'lead_id' => '', 'event_id' => '', 'eligible' => !$retry && $decision === 'synthetic-decision',
    ];
    $row = $store->rows[$id];
    return ['recorded' => true, 'conflict' => $row['fingerprint'] !== $fingerprint, 'row' => $row, 'repository' => $store];
}

function reply(int $status, string $code, bool $retryable = false): array {
    return ['status' => $status, 'accepted' => false, 'code' => $code, 'retryable' => $retryable];
}

function consent_denied_snapshot(): array { return ['measurement_eligible' => false]; }

function consent_link_accepted(array $handle, array $receipt, string $raw, bool $intake_only = false): array {
    $store = $handle['repository'];
        $row = $store->link($handle['row']['request_id'], $handle['row']['fingerprint'], $receipt['lead_id'], $receipt['event_id']);
        if ($intake_only) return consent_denied_snapshot();
    return ['measurement_eligible' => $row['eligible']];
}

function relay_accepted_enquiry(string $raw, array $capture, bool $intake_only = false, ?callable $scoped_link = null): array {
    if ($GLOBALS['lose_ack']) {
        $GLOBALS['lose_ack'] = false;
        return reply(503, 'ACCEPTANCE_UNCERTAIN_RETRY_SAME_ID', true);
    }
    $id = $capture['row']['request_id'];
    $body = ['status' => 200, 'accepted' => true, 'lead_id' => 'synthetic-lead-' . $id, 'event_id' => 'synthetic-event-' . $id];
    $body['measurement'] = $scoped_link ? $scoped_link($capture, $body, $raw) : consent_link_accepted($capture, $body, $raw, $intake_only);
    $body['measurement_eligible'] = $body['measurement']['measurement_eligible'];
    return $body;
}

function receive(WP_REST_Request $request): array {
    $raw = $request->raw;
    $capture = consent_stage_submission($raw, consent_request_is_retry($request), null, $request->get_header('x-bsre-consent-decision'));
    if ($capture['conflict']) return reply(409, 'REQUEST_ID_CONFLICT');
    return relay_accepted_enquiry($raw, $capture);
}

function verify_receipt(array $result, string $id, bool $eligible): void {
    check($result['status'] === 200 && $result['accepted'] === true && $result['lead_id'] === 'synthetic-lead-' . $id
        && $result['event_id'] === 'synthetic-event-' . $id && $result['measurement_eligible'] === $eligible,
        'accepted stable receipt for ' . $id . ' with expected measurement release');
}

$fixture = new FixtureStore();
$lose_ack = false;
$normal = new WP_REST_Request('{"request_id":"first"}');
verify_receipt(receive($normal), 'first', true);
$original = $fixture->rows['first'];
verify_receipt(receive($normal), 'first', false);
verify_receipt(receive(new WP_REST_Request($normal->raw, '1')), 'first', false);
check($fixture->rows['first'] === $original, 'both replays preserve original capture');
check(receive(new WP_REST_Request('{"request_id":"first","changed":true}'))['status'] === 409, 'changed body conflicts');

$lost = new WP_REST_Request('{"request_id":"lost"}');
$lose_ack = true;
check(receive($lost)['status'] === 503 && $fixture->rows['lost']['state'] === 'STAGED'
    && $fixture->rows['lost']['eligible'], 'late first link has original consent but no prior local acceptance');
verify_receipt(receive(new WP_REST_Request($lost->raw, '1')), 'lost', false);
check($fixture->rows['lost']['state'] === 'ACCEPTED' && $fixture->rows['lost']['eligible'], 'retry links original capture');
verify_receipt(receive($lost), 'lost', false);

$fixture->includeLinkState = false;
verify_receipt(receive(new WP_REST_Request('{"request_id":"no-link-evidence"}')), 'no-link-evidence', false);
$fixture->includeLinkState = true;

$raw = '{"request_id":"country"}';
$capture = consent_stage_submission($raw, false, null, 'synthetic-decision');
verify_receipt(relay_accepted_enquiry($raw, $capture, true), 'country', false);
verify_receipt(relay_accepted_enquiry($raw, $capture, false,
    static fn () => ['measurement_eligible' => true]), 'country', true);
echo "shared receipt retry cases passed\n";
"""


ADMISSION_FIXTURE = rb"""<?php
declare(strict_types=1);

function check(bool $ok, string $case): void {
    if (!$ok) throw new RuntimeException($case);
}

function archive_admission_enabled(): bool { return $GLOBALS['admission_enabled']; }
function consent_request_is_retry($request): bool { return $request->retry; }
function reply(int $status, string $code, bool $retryable = false): array {
    return ['status' => $status, 'code' => $code, 'retryable' => $retryable];
}
function consent_stage_submission(string $raw, bool $retry, $store, string $decision, $key, ?array $admission): array {
    check($raw === '{"request_id":"original"}' && $store === null && $key === null
        && $decision === 'consented' && $retry === $GLOBALS['expected_retry']
        && $admission === $GLOBALS['expected_admission'], 'capture arguments');
    return ['recorded' => $GLOBALS['recorded'], 'conflict' => $GLOBALS['conflict']];
}
function relay_accepted_enquiry(string $raw, array $capture, bool $intake_only, ?callable $link, ?array $admission): array {
    check($raw === '{"request_id":"original"}' && $link === null, 'the replay body or callback changed');
    $GLOBALS['relayed']++;
    return ['intake_only' => $intake_only, 'admission' => $admission, 'capture' => $capture];
}
function receive(object $request, ?array $admission): array {
    $raw = '{"request_id":"original"}';
    $capture = consent_stage_submission($raw, consent_request_is_retry($request), null,
        $request->get_header('x-bsre-consent-decision'), null, $admission);
    if ($capture['conflict']) return reply(409, 'REQUEST_ID_CONFLICT');
    if (archive_admission_enabled() && !$capture['recorded']) return reply(503, 'ADMISSION_UNCONFIRMED', true);
    return relay_accepted_enquiry($raw, $capture, false, null, $admission);
}

$request = new class {
    public bool $retry = false;
    public function get_header(string $name): string {
        check($name === 'x-bsre-consent-decision', 'unexpected header');
        return 'consented';
    }
};
$conflict = false;
$recorded = true;
$relayed = 0;
foreach ([false, true] as $admission_enabled) {
    $expected_admission = $admission_enabled ? ['request_id' => 'original', 'lease' => 'synthetic'] : null;
    foreach ([false, true] as $expected_retry) {
        $request->retry = $expected_retry;
        $response = receive($request, $expected_admission);
        check($response['intake_only'] === $expected_retry && $response['admission'] === $expected_admission
            && $response['capture'] === ['recorded' => true, 'conflict' => false], 'retry and admission must compose');
    }
}
$recorded = false;
check(receive($request, $expected_admission) === ['status' => 503, 'code' => 'ADMISSION_UNCONFIRMED', 'retryable' => true],
    'unrecorded admission must hold');
$conflict = true;
check(receive($request, $expected_admission)['status'] === 409 && $relayed === 4, 'a conflict or hold cannot relay');
echo "reload admission retry cases passed\n";
"""


class SharedReceiptRetryTests(unittest.TestCase):
    def test_unpinned_input_is_refused(self):
        with self.assertRaisesRegex(ValueError, "SHARED_RECEIPT_RETRY_ARCHIVE_CHANGED"):
            BUILD["build"](b"synthetic non-review archive")

    def test_transforms_reject_missing_or_repeated_anchors(self):
        for name, source in (("shared_receive", FIXTURE), ("reload_shared_receive", ADMISSION_FIXTURE),
                             ("first_durable_link", FIXTURE)):
            with self.subTest(name=name):
                for raw in (b"<?php\n", source + source):
                    with self.assertRaisesRegex(ValueError, "SHARED_RECEIPT_RETRY_ANCHOR_CHANGED"):
                        BUILD[name](raw)

    def test_only_initial_unmarked_durable_link_can_return_measurement(self):
        reviewed = BUILD["first_durable_link"](BUILD["shared_receive"](FIXTURE))
        self.verify_php(reviewed, b"shared receipt retry cases passed")

    def test_reload_variant_preserves_admission_and_retry_guards(self):
        reviewed = BUILD["reload_shared_receive"](ADMISSION_FIXTURE)
        self.verify_php(reviewed, b"reload admission retry cases passed")

    def verify_php(self, fixture, success):
        php = os.environ.get("BSRE_SHARED_RECEIPT_TEST_PHP", "php")
        completed = subprocess.run(
            [php, "-n"], input=fixture, capture_output=True, timeout=10, check=False,
        )
        self.assertEqual(completed.returncode, 0, (completed.stdout + completed.stderr).decode("utf-8", "replace"))
        self.assertEqual(completed.stdout.strip(), success)


if __name__ == "__main__":
    unittest.main()
