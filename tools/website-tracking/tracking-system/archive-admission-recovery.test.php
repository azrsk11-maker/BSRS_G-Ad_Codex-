<?php
declare(strict_types=1);

namespace {
    const FIXTURE_ID = '72110000-0000-4000-8000-000000000001';
    const FIXTURE_LEAD = 'BSRE-72110000-0000-4000-8000-000000000002';
    const FIXTURE_EVENT = 'evt_72110000-0000-4000-8000-000000000003';
    const OTHER_EVENT = 'evt_72110000-0000-4000-8000-000000000004';
    const REST_STATUS = '/bsre/v1/offplan-country/off-plan-dubai-de-de/receipt-recovery/status';
    const ARRAY_A = 'ARRAY_A';
    const BSRE_LEAD_HMAC_SECRET = 'SYNTHETIC FIXTURE HMAC MATERIAL ONLY';
    const BSRE_LEAD_RECEIVER_URL = 'https://example.invalid/fixture';
    const BSRE_RETENTION_ADMISSION_ENABLED = true;

    final class WP_REST_Request {
        public function __construct(
            private string $body,
            private string $route = REST_STATUS,
            private string $method = 'POST',
            private string $csrf = 'fixture-csrf',
        ) {}
        public function get_route(): string { return $this->route; }
        public function get_method(): string { return $this->method; }
        public function get_body(): string { return $this->body; }
        public function get_header(string $name): string { return $name === 'x-bsre-csrf' ? $this->csrf : ''; }
    }

    final class WP_REST_Response {
        public function __construct(private int $status, public array $data) {}
        public function get_status(): int { return $this->status; }
    }

    final class FixtureDb {
        public string $prefix = 'synthetic_';
        public ?array $row = null;
        public int $reads = 0;
        public function prepare(string $query, string $id): string {
            check(str_contains($query, 'WHERE request_id=%s LIMIT 1') && $id === FIXTURE_ID, 'scoped prepared lookup');
            return $query;
        }
        public function get_row(string $query, string $format): ?array {
            $this->reads++;
            return $this->row;
        }
    }

    final class FixtureRepository {
        public int $links = 0;
        public function link(string $id, string $fingerprint, string $lead, string $event): array {
            global $wpdb;
            check($id === FIXTURE_ID && $fingerprint === $wpdb->row['fingerprint']
                && $lead === FIXTURE_LEAD && $event === FIXTURE_EVENT, 'exact receipt link');
            $this->links++;
            return $wpdb->row = array_replace($wpdb->row, [
                'state' => 'ACCEPTED', 'delivery_pending' => 0, 'lead_id' => $lead, 'event_id' => $event,
            ]);
        }
    }

    function check(bool $ok, string $label): void {
        if (!$ok) throw new RuntimeException($label);
    }
    function home_url(string $path): string { return 'https://example.invalid' . $path; }
    function wp_salt(string $scheme): string { return 'SYNTHETIC SALT FOR FIXTURE TEST ONLY'; }
    function wp_json_encode(mixed $value): string { return json_encode($value, JSON_THROW_ON_ERROR); }
    function is_wp_error($value): bool { return false; }
    function wp_remote_retrieve_response_code(array $value): int { return $value['status']; }
    function wp_remote_retrieve_body(array $value): string { return wp_json_encode($value['body']); }
    function add_action(string $name, string $callback): void {
        check($name === 'rest_api_init', 'route action');
        $GLOBALS['fixture_action'] = $callback;
    }
    function register_rest_route(string $namespace, string $route, array $handler): void {
        $GLOBALS['fixture_routes']['/' . $namespace . $route] = $handler;
    }
}

namespace BSRE\Enquiries {
    const OFFPLAN_COUNTRY_COOKIE = '__Host-bsre_offplan_country_session';
    function origin(string $url): string { return rtrim($url, '/'); }
    function response(int $status, array $body): \WP_REST_Response { return new \WP_REST_Response($status, $body); }
    function offplan_country_rest_suffix(string $path, string $phase): string {
        return '/offplan-country/' . trim($path, '/') . '/' . $phase;
    }
    function offplan_country_transport_guard(\WP_REST_Request $request, string $path, string $phase): ?\WP_REST_Response {
        return $request->get_route() === '/bsre/v1' . offplan_country_rest_suffix($path, $phase)
            ? null : response(503, ['code' => 'NOT_CONFIGURED']);
    }
    function offplan_country_csrf_salt(string $path): string { return 'fixture:' . $path; }
    function valid_csrf(string $token, string $session, string $salt, int $now): bool { return $token === 'fixture-csrf'; }
    function consent_choice_object(string $raw): object { return json_decode($raw, false, 8, JSON_THROW_ON_ERROR); }
    function limited(string $key, int $seconds, int $limit): bool { return $GLOBALS['fixture_limited']; }
    function client_address(): string { return '127.0.0.1'; }
    function offplan_country_ad_owns_capture(array $row, string $path): bool {
        return $path === '/off-plan-dubai-de-de/' && $row['notice_version'] === 'SYNTHETIC_GERMAN'
            && (int) $row['known'] === 1 && (int) $row['ad_measurement'] === 1 && (int) $row['eligible'] === 1;
    }
    function send_envelope(string $url, string $wire): array {
        \check($url === BSRE_LEAD_RECEIVER_URL, 'fixture destination');
        $request = json_decode($wire, true, 8, JSON_THROW_ON_ERROR);
        \check(array_keys($request) === ['version', 'purpose', 'request_id', 'timestamp', 'signature']
            && $request['purpose'] === 'bsre-receipt-status-v1' && $request['request_id'] === FIXTURE_ID
            && hash_equals(hash_hmac('sha256', "bsre-receipt-status-v1\n" . $request['timestamp'] . "\n" . FIXTURE_ID,
                BSRE_LEAD_HMAC_SECRET), $request['signature']), 'signed status only');
        $GLOBALS['fixture_transport_calls']++;
        return ['status' => 200, 'body' => $GLOBALS['fixture_receiver_reply']];
    }
    function consent_repository(): \FixtureRepository { return $GLOBALS['fixture_repository']; }
}

namespace {
    use BSRE\Enquiries as Intake;
    use BSRE\ReceiptRecovery as Receipt;

    $temporary = tempnam(sys_get_temp_dir(), 'bsre-recovery-test-');
    check(is_string($temporary) && unlink($temporary) && mkdir($temporary), 'private fixture directory');
    $files = [
        'archive.php' => file_get_contents(__DIR__ . '/archive-admission-runtime.php'),
        'retention-admission-crypto.php' => '<?php',
        'retention-admission-status.php' => file_get_contents(__DIR__ . '/receipt-status.php'),
        'retention-admission-recovery.php' => file_get_contents(__DIR__ . '/receipt-recovery.php'),
    ];
    try {
        foreach ($files as $name => $contents) file_put_contents($temporary . '/' . $name, $contents);
        define('ABSPATH', $temporary . '/');
        require $temporary . '/archive.php';
        $fixture_routes = [];
        $fixture_action();
        check($fixture_routes === [], 'feature off registers nothing');
        define('BSRE_ARCHIVE_ADMISSION_RECEIPT_RECOVERY_ENABLED', true);
        $fixture_action();
        check(array_keys($fixture_routes) === [REST_STATUS]
            && $fixture_routes[REST_STATUS]['methods'] === 'POST', 'only exact German status route');
        $status = $fixture_routes[REST_STATUS]['callback'];

        $session = str_repeat('a', 64);
        $_COOKIE[Intake\OFFPLAN_COUNTRY_COOKIE] = $session;
        $path = Intake\ARCHIVE_RECEIPT_RECOVERY_PATH;
        $token = Intake\archive_receipt_recovery_issue(FIXTURE_ID, $session, $path, time());
        $decoded = base64_decode(strtr($token, '-_', '+/'), true);
        check(is_string($decoded) && !str_contains($token, FIXTURE_ID) && !str_contains($decoded, FIXTURE_ID), 'opaque identifier');
        check($token !== Intake\archive_receipt_recovery_issue(FIXTURE_ID, $session, $path, time()), 'fresh encryption nonce');
        $body = wp_json_encode(['proof' => $token]);
        $unknown = ['status' => 'UNCONFIRMED'];
        $fixture_transport_calls = 0;
        $fixture_limited = false;
        $fixture_repository = new FixtureRepository();
        $wpdb = new FixtureDb();

        check($status(new WP_REST_Request($body, method: 'GET'))->get_status() === 404, 'POST only');
        check($status(new WP_REST_Request($body, route: '/wrong'))->get_status() === 503, 'exact REST path');
        check($status(new WP_REST_Request($body, csrf: 'wrong'))->get_status() === 403, 'CSRF gate');
        check($status(new WP_REST_Request(wp_json_encode(['proof' => $token, 'request_id' => FIXTURE_ID])))->get_status() === 400,
            'reject caller-selected identifiers');
        $fixture_limited = true;
        check($status(new WP_REST_Request($body))->get_status() === 429, 'bounded status requests');
        $fixture_limited = false;
        $_COOKIE[Intake\OFFPLAN_COUNTRY_COOKIE] = str_repeat('b', 64);
        check($status(new WP_REST_Request($body))->data === $unknown, 'other session holds');
        $_COOKIE[Intake\OFFPLAN_COUNTRY_COOKIE] = $session;
        $foreign = Intake\archive_receipt_recovery_issue(FIXTURE_ID, $session, '/off-plan-dubai-fr-fr/', time());
        $expired = Intake\archive_receipt_recovery_issue(FIXTURE_ID, $session, $path, time() - Receipt\RECOVERY_SECONDS);
        $tampered = ($token[0] === 'A' ? 'B' : 'A') . substr($token, 1);
        foreach ([$foreign, $expired, $tampered] as $bad) {
            check($status(new WP_REST_Request(wp_json_encode(['proof' => $bad])))->data === $unknown, 'invalid proof holds');
        }
        check($wpdb->reads === 0 && $fixture_transport_calls === 0, 'proof gates before lookup');

        check($status(new WP_REST_Request($body))->data === $unknown && $fixture_transport_calls === 0, 'unknown capture holds');
        $wpdb->row = ['request_id' => FIXTURE_ID, 'state' => 'STAGED', 'delivery_pending' => 1,
            'decision_version' => str_repeat('d', 32), 'notice_version' => 'SYNTHETIC_FRENCH',
            'known' => 1, 'ad_measurement' => 1, 'eligible' => 1, 'subject_key' => str_repeat('c', 64),
            'fingerprint' => str_repeat('a', 64), 'lead_id' => '', 'event_id' => ''];
        check($status(new WP_REST_Request($body))->data === $unknown && $fixture_transport_calls === 0, 'foreign capture holds');
        $wpdb->row['notice_version'] = 'SYNTHETIC_GERMAN';
        $fixture_receiver_reply = ['status' => 'ACCEPTED', 'request_id' => FIXTURE_ID,
            'lead_id' => FIXTURE_LEAD, 'event_id' => FIXTURE_EVENT];
        $expected = ['status' => 'ACCEPTED', 'reference' => FIXTURE_LEAD];
        check($status(new WP_REST_Request($body))->data === $expected && $fixture_repository->links === 1, 'link exact pending receipt');
        check($status(new WP_REST_Request($body))->data === $expected && $fixture_transport_calls === 2
            && $fixture_repository->links === 1, 'accepted replay checks current status without relinking');
        $fixture_receiver_reply['event_id'] = OTHER_EVENT;
        check($status(new WP_REST_Request($body))->data === $unknown, 'receiver event mismatch holds');
        $fixture_receiver_reply = $unknown;
        check($status(new WP_REST_Request($body))->data === $unknown, 'receiver retirement hold cannot use cached acceptance');
        check($fixture_repository->links === 1 && $fixture_transport_calls === 4, 'no extra links');
        echo "Archive German receipt recovery checks passed\n";
    } finally {
        foreach ($files as $name => $contents) if (is_file($temporary . '/' . $name)) unlink($temporary . '/' . $name);
        rmdir($temporary);
    }
}
