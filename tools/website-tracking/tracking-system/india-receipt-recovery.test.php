<?php
declare(strict_types=1);

namespace BSRE\Enquiries {
    const COOKIE = '__Host-bsre_session';
    const INDIA_OFFPLAN_PAGE_ID = 26865;
    const INDIA_OFFPLAN_PAGE_SLUG = 'off-plan-dubai-en-in';
    const INDIA_OFFPLAN_PAGE_PATH = '/off-plan-dubai-en-in/';
    function table_name(): string { return 'wp_bsre_rate_limits'; }
    function ready(): bool { return true; }
    function registered_service_page_id(string $slug): int { return 26751; }
    function live_paths(): array { return ['off-plan' => '/enquire/off-plan/']; }
    function offplan_india_source(): string { return 'Owned fixture'; }
    function owned_parent_url(string $url, string $path): string {
        return $url === 'https://example.invalid' . $path ? $url : '';
    }
    function same_origin_request(\WP_REST_Request $request): bool {
        return $request->get_header('origin') === 'https://example.invalid';
    }
    function valid_csrf(string $token, string $session, string $salt, int $now): bool {
        return $token === 'verified' && $session === str_repeat('a', 64);
    }
    function response(int $code, array $body): \WP_REST_Response { return new \WP_REST_Response($code, $body); }
    function client_address(): string { return '192.0.2.1'; }
    function limited(string $key, int $seconds, int $limit): bool { return $GLOBALS['limited']; }
}

namespace {
    use BSRE\IndiaReceiptRecovery as India;
    use BSRE\ReceiptRecovery as Receipt;

    final class WP_REST_Request {
        public function __construct(private string $route, private string $body, private array $headers) {}
        public function get_route(): string { return $this->route; }
        public function get_method(): string { return 'POST'; }
        public function get_body(): string { return $this->body; }
        public function get_header(string $name): string { return $this->headers[$name] ?? ''; }
    }

    final class WP_REST_Response {
        public function __construct(public int $code, public array $body) {}
    }

    final class ScopeFixtureDatabase {
        public string $prefix = 'wp_';
        public int $scopeTables = 2;
        public array $row = [];
        public array $buckets = [];
        public int $captureReads = 0;
        public int $connection = 17;
        public function prepare(string $sql, ...$args): array { return [$sql, $args]; }
        public function get_var(array $statement): mixed {
            [$sql, $args] = $statement;
            if (str_contains($sql, 'information_schema.TABLES')) return $this->scopeTables;
            if (str_contains($sql, 'SELECT hits FROM wp_bsre_rate_limits')) {
                $expires = $this->buckets[$args[0]] ?? 0;
                return $expires > $args[1] ? '1' : null;
            }
            throw new \RuntimeException('Unexpected DB read');
        }
        public function get_row(array $statement, string $mode): ?array {
            if (!str_contains($statement[0], 'SELECT request_id,fingerprint,created_at,state,delivery_pending,lead_id,event_id')) {
                throw new \RuntimeException('Unexpected capture projection');
            }
            $this->captureReads++;
            return ($this->row['request_id'] ?? '') === $statement[1][0] ? $this->row : null;
        }
        public function query(array $statement): int {
            [$sql, [$marker, $expires, $connection]] = $statement;
            if (!str_contains($sql, 'WHERE CONNECTION_ID()=%d')) throw new \RuntimeException('Missing connection guard');
            if ($this->connection !== $connection || isset($this->buckets[$marker])) return 0;
            $this->buckets[$marker] = $expires;
            return 1;
        }
    }

    function wp_salt(string $part): string { return str_repeat('fixture', 8); }
    function wp_generate_uuid4(): string { return '00000000-0000-4000-a000-000000000001'; }
    function get_post_type(int $id): string { return 'page'; }
    function get_post_status(int $id): string { return $GLOBALS['pageStatus']; }
    function get_page_template_slug(int $id): string { return ''; }
    function get_post_field(string $name, int $id, string $context): string|int {
        return ['post_name' => 'off-plan-dubai-en-in', 'post_parent' => 0, 'post_password' => ''][$name];
    }
    function get_page_uri(int $id): string { return 'off-plan-dubai-en-in'; }
    function get_permalink(int $id): string { return 'https://example.invalid/off-plan-dubai-en-in/'; }
    function register_rest_route(string $namespace, string $path, array $details): void {
        $GLOBALS['routes'][] = $namespace . $path;
    }
    function ensure(bool $pass, string $case): void {
        if (!$pass) throw new \RuntimeException($case);
        $GLOBALS['checks']++;
    }
    function request(string $part, array $body, array $headers = []): WP_REST_Request {
        return new WP_REST_Request('/bsre/v1' . ($part === 'lead' ? '/lead' : '/india/receipt-recovery/' . $part),
            json_encode($body), $headers + ['x-bsre-csrf' => 'verified', 'content-type' => 'application/json', 'origin' => 'https://example.invalid']);
    }

    define('ARRAY_A', 'ARRAY_A');
    require __DIR__ . '/india-receipt-recovery-wordpress.php';
    $checks = 0;
    $routes = [];
    $limited = false;
    $pageStatus = 'publish';
    $wpdb = new ScopeFixtureDatabase();
    $session = str_repeat('a', 64);
    $_COOKIE[BSRE\Enquiries\COOKIE] = $session;
    $now = time();
    $id = wp_generate_uuid4();
    $page = ['page_proof' => India\page_proof($now)];
    India\register_routes();
    ensure($routes === [], 'Missing opt-in registers no routes');
    ensure(India\handle(request('proof', $page), 'proof')->code === 404, 'Missing opt-in refuses direct handler');
    define('BSRE_INDIA_RECEIPT_RECOVERY_REVIEW_ENABLED', true);
    India\register_routes();
    ensure($routes === ['bsre/v1/india/receipt-recovery/proof', 'bsre/v1/india/receipt-recovery/status'], 'Exact route pair');
    ensure(India\handle(request('status', $page), 'proof')->code === 404, 'Crossed endpoint');
    ensure(India\handle(request('proof', $page, ['origin' => 'https://different.invalid']), 'proof')->code === 403, 'Cross-origin');
    ensure(India\handle(request('proof', $page, ['x-bsre-csrf' => 'wrong']), 'proof')->code === 403, 'Wrong CSRF');
    ensure(India\handle(request('proof', ['page_proof' => 'invalid']), 'proof')->code === 403, 'Wrong page proof');
    ensure(India\handle(request('proof', $page + ['extra' => null]), 'proof')->code === 400, 'Extra transport field');
    ensure(!India\valid_page_proof(India\page_proof($now - 7200), $now), 'Expired page proof');
    ensure(!India\valid_page_proof(India\page_proof($now + 1), $now), 'Future page proof');
    $pageStatus = 'draft';
    ensure(India\handle(request('proof', $page), 'proof')->code === 404, 'Draft cannot mint');
    $pageStatus = 'publish';
    $limited = true;
    ensure(India\handle(request('proof', $page), 'proof')->code === 429, 'Native rate limit');
    $limited = false;
    $wpdb->scopeTables = 1;
    ensure(India\handle(request('proof', $page), 'proof')->code === 503, 'Both transactional storage engines required');
    $wpdb->scopeTables = 2;
    $mint = India\handle(request('proof', $page), 'proof');
    ensure($mint->code === 200 && $mint->body['request_id'] === $id && $mint->body['expires_in'] === 900, 'Mint fresh server ID');
    $proof = $mint->body['proof'];
    $lead = request('lead', [], ['x-bsre-india-receipt-proof' => $proof]);
    ensure(India\capture_scope($lead, $id, $session) === 'en-IN', 'Proof belongs to original shared intake');
    ensure(India\capture_scope(request('lead', []), $id, $session) === '', 'Unmarked generic intake');
    ensure(India\capture_scope($lead, '00000000-0000-4000-a000-000000000002', $session) === '', 'Different request ID');
    ensure(India\capture_scope($lead, $id, str_repeat('b', 64)) === '', 'Different session');
    $expired = Receipt\issue($id, $session, India\secret(), $now - 900);
    ensure(India\capture_scope(request('lead', [], ['x-bsre-india-receipt-proof' => $expired]), $id, $session) === '', 'Expired intake proof');

    $nativeRow = ['request_id' => $id, 'created_at' => $now, 'fingerprint' => str_repeat('a', 64),
        'state' => 'ACCEPTED', 'delivery_pending' => 0, 'lead_id' => 'lead-fixture', 'event_id' => 'event-fixture'];
    $wpdb->row = $nativeRow;
    $status = request('status', ['proof' => $proof]);
    $crossProof = Receipt\issue($id, $session, wp_salt('auth'), $now);
    ensure(India\handle(request('status', ['proof' => $crossProof]), 'status')->body === ['status' => 'UNCONFIRMED']
        && $wpdb->captureReads === 0, 'Shared UAE proof refused before capture read');
    ensure(India\handle($status, 'status')->body === ['status' => 'UNCONFIRMED'], 'Generic capture lacks authority');
    try {
        India\record_scope($id, $nativeRow['fingerprint'], $now, 18);
        throw new \LogicException('Scope crossed DB connection');
    } catch (\RuntimeException $expected) {
        ensure($wpdb->buckets === [], 'Invalid transaction connection creates no marker');
    }
    India\record_scope($id, $nativeRow['fingerprint'], $now, 17);
    ensure(India\handle($status, 'status')->body === ['status' => 'ACCEPTED', 'reference' => 'lead-fixture'],
        'Only a verified original capture returns a minimal receipt');
    $wpdb->row['fingerprint'] = str_repeat('b', 64);
    ensure(India\handle($status, 'status')->body === ['status' => 'UNCONFIRMED'], 'Different capture bytes');
    $wpdb->row = $nativeRow;
    $wpdb->row['created_at']++;
    ensure(India\handle($status, 'status')->body === ['status' => 'UNCONFIRMED'], 'Different capture generation');
    $wpdb->row = $nativeRow;
    $wpdb->buckets[India\scope_marker($id, $nativeRow['fingerprint'], $now)] = $now;
    ensure(India\handle($status, 'status')->body === ['status' => 'UNCONFIRMED'], 'Logically expired marker');
    echo "India receipt authority: $checks checks passed\n";
}
