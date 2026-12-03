<?php
declare(strict_types=1);

namespace BSRE\Enquiries {
    const OFFPLAN_COUNTRY_COOKIE = '__Host-bsre_offplan_country_session';

    function offplan_country_rest_suffix(string $path, string $phase): string
    {
        return '/offplan-country/' . trim($path, '/') . '/' . $phase;
    }

    function offplan_country_csrf_salt(string $path): string
    {
        return hash_hmac('sha256', 'bsre-country-offplan-csrf-v1|' . $path, wp_salt('auth'));
    }

    // Model the native route/binding, origin and media checks without booting WordPress.
    function offplan_country_transport_guard(\WP_REST_Request $request, string $path, string $phase): ?\WP_REST_Response
    {
        if ($request->get_route() !== '/bsre/v1' . offplan_country_rest_suffix($path, $phase)
            || !$GLOBALS['fixture_published']) return response(503, ['code' => 'NOT_CONFIGURED']);
        if ($request->get_header('origin') !== \FIXTURE_ORIGIN) return response(403, ['code' => 'CSRF_FAILED']);
        if ($request->get_header('content-type') !== 'application/json') return response(415, ['code' => 'UNSUPPORTED_MEDIA_TYPE']);
        return null;
    }

    function offplan_country_ad_owns_capture(array $row, string $path): bool
    {
        return $path === \GERMAN_PATH && $row['notice_version'] === \GERMAN_NOTICE && (int) $row['known'] === 1
            && (int) $row['eligible'] === 1 && (int) $row['ad_measurement'] === 1
            && preg_match('/\A[a-f0-9]{64}\z/', $row['subject_key']) === 1;
    }

    function response(int $code, array $body): \WP_REST_Response { return new \WP_REST_Response($code, $body); }
    function client_address(): string { return '192.0.2.10'; }
    function limited(string $key, int $interval, int $limit): bool { return false; }
    function ready(): bool { return true; }
    function consent_repository(): \SyntheticRepository { return new \SyntheticRepository(); }

    function send_envelope(string $destination, string $json): array
    {
        \same(BSRE_LEAD_RECEIVER_URL, $destination, 'Unexpected receiver');
        $envelope = json_decode($json, true, 8, JSON_THROW_ON_ERROR);
        \same(['version', 'purpose', 'request_id', 'timestamp', 'signature'], array_keys($envelope), 'Status envelope contains lead data');
        \same(1, $envelope['version'], 'Status wire version');
        \same('bsre-receipt-status-v1', $envelope['purpose'], 'Status purpose');
        \same(\REQUEST_ID, $envelope['request_id'], 'Status UUID changed');
        \same(1, preg_match('/\A[0-9]{13}\z/', $envelope['timestamp']), 'Status timestamp');
        $signed = "bsre-receipt-status-v1\n" . $envelope['timestamp'] . "\n" . \REQUEST_ID;
        \same(hash_hmac('sha256', $signed, BSRE_LEAD_HMAC_SECRET), $envelope['signature'], 'Status signature');
        $GLOBALS['fixture_counts']['lookup']++;
        return [200, json_encode(['status' => 'ACCEPTED', 'request_id' => \REQUEST_ID,
            'lead_id' => \LEAD_ID, 'event_id' => \EVENT_ID], JSON_THROW_ON_ERROR)];
    }
}

namespace {
    use BSRE\Enquiries as Intake;
    use BSRE\RegionalReceiptRecovery as Regional;

    const ARRAY_A = 'ARRAY_A';
    const FIXTURE_ORIGIN = 'https://blackswanrealestate.ae';
    const BSRE_LEAD_RECEIVER_URL = 'https://receiver.invalid/status';
    const BSRE_LEAD_HMAC_SECRET = 'fixture-signing-material-never-production';
    const SECRET = 'fixture-wordpress-auth-never-production';
    const SESSION = 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa';
    const OTHER_SESSION = 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb';
    const REQUEST_ID = '00000000-0000-4000-8000-000000000001';
    const OTHER_ID = '00000000-0000-4000-8000-000000000002';
    const LEAD_ID = 'BSRE-00000000-0000-4000-8000-000000000003';
    const EVENT_ID = 'evt_00000000-0000-4000-8000-000000000004';
    const FRENCH_PATH = '/off-plan-dubai-fr-fr/';
    const TAIWAN_PATH = '/off-plan-dubai-zh-hant-tw/';
    const GERMAN_PATH = '/off-plan-dubai-de-de/';
    const GERMAN_NOTICE = 'bsre-de-offplan-ads-local-notice-v2';
    const UNKNOWN = ['status' => 'UNCONFIRMED'];
    const ACCEPTED = ['status' => 'ACCEPTED', 'reference' => LEAD_ID];

    final class WP_REST_Request
    {
        public function __construct(private string $route, private string $method, private string $body, private array $headers) {}
        public function get_route(): string { return $this->route; }
        public function get_method(): string { return $this->method; }
        public function get_body(): string { return $this->body; }
        public function get_header(string $name): string { return $this->headers[$name] ?? ''; }
    }

    final class WP_REST_Response
    {
        public function __construct(public readonly int $code, public readonly array $body) {}
    }

    final class SyntheticDatabase
    {
        public string $prefix = 'fixture_';
        public ?array $capture = null;
        public function prepare(string $query, string $id): string
        {
            same(REQUEST_ID, $id, 'Unexpected capture query UUID');
            same(true, str_contains($query, 'FROM fixture_bsre_consent_captures WHERE request_id=%s LIMIT 1'), 'Capture query lost UUID scope');
            return $query;
        }
        public function get_row(string $query, string $format): ?array
        {
            same(ARRAY_A, $format, 'Unexpected capture result mode');
            $GLOBALS['fixture_counts']['database']++;
            return $this->capture;
        }
    }

    final class SyntheticRepository
    {
        public function link(string $id, string $fingerprint, string $lead, string $event): array
        {
            $row = $GLOBALS['wpdb']->capture;
            same([REQUEST_ID, $row['fingerprint'], LEAD_ID, EVENT_ID], [$id, $fingerprint, $lead, $event], 'Receipt link changed identity');
            $GLOBALS['fixture_counts']['link']++;
            return $GLOBALS['wpdb']->capture = array_replace($row, ['state' => 'ACCEPTED', 'delivery_pending' => 0,
                'lead_id' => $lead, 'event_id' => $event]);
        }
    }

    function same(mixed $expected, mixed $actual, string $check): void
    {
        if ($expected !== $actual) throw new RuntimeException($check);
    }

    function register_rest_route(string $namespace, string $path, array $definition): void
    {
        $key = '/' . $namespace . $path;
        if (isset($GLOBALS['fixture_routes'][$key])) throw new RuntimeException('Duplicate route');
        $GLOBALS['fixture_routes'][$key] = $definition;
    }
    function wp_salt(string $name): string { same('auth', $name, 'Unexpected key domain'); return SECRET; }
    function wp_generate_uuid4(): string { $GLOBALS['fixture_minted']++; return REQUEST_ID; }
    function wp_json_encode(array $value): string { return json_encode($value, JSON_THROW_ON_ERROR); }
    function is_wp_error(mixed $value): bool { return false; }
    function wp_remote_retrieve_response_code(array $response): int { return $response[0]; }
    function wp_remote_retrieve_body(array $response): string { return $response[1]; }

    function request_for(string $path, string $operation, string $body, array $overrides = []): WP_REST_Request
    {
        $route = '/bsre/v1' . Intake\offplan_country_rest_suffix($path, 'receipt-recovery/' . $operation);
        $csrf = Intake\csrf_token(SESSION, time() - 3, Intake\offplan_country_csrf_salt($path));
        return new WP_REST_Request($overrides['route'] ?? $route, $overrides['method'] ?? 'POST', $body, [
            'origin' => $overrides['origin'] ?? FIXTURE_ORIGIN,
            'content-type' => $overrides['content-type'] ?? 'application/json',
            'x-bsre-csrf' => $overrides['token'] ?? $csrf,
        ]);
    }

    function send(string $path, string $operation, string $body, array $overrides = []): WP_REST_Response
    {
        $route = '/bsre/v1' . Intake\offplan_country_rest_suffix($path, 'receipt-recovery/' . $operation);
        return ($GLOBALS['fixture_routes'][$route]['callback'])(request_for($path, $operation, $body, $overrides));
    }

    function capture(string $path, bool $pending = false, bool $adsGranted = false): array
    {
        $decision = substr(hash_hmac('sha256', 'bsre-offplan-country-receipt-v1|' . $path . '|' . REQUEST_ID, SECRET), 0, 32);
        return ['request_id' => REQUEST_ID, 'fingerprint' => hash('sha256', 'synthetic immutable original bytes'),
            'state' => $pending ? 'STAGED' : 'ACCEPTED', 'delivery_pending' => $pending ? 1 : 0,
            'lead_id' => $pending ? '' : LEAD_ID, 'event_id' => $pending ? '' : EVENT_ID,
            'decision_version' => $adsGranted ? 'original-consent-receipt' : $decision,
            'notice_version' => $adsGranted ? GERMAN_NOTICE : 'ordinary-intake-notice',
            'subject_key' => $adsGranted ? hash('sha256', 'synthetic-original-ads-subject') : '',
            'known' => (int) $adsGranted, 'ad_measurement' => (int) $adsGranted, 'eligible' => (int) $adsGranted];
    }

    function check_response(string $name, callable $perform, int $code, array $body, array $effects = [0, 0, 0]): void
    {
        $before = $GLOBALS['fixture_counts'];
        $response = $perform();
        same([$code, $body], [$response->code, $response->body], $name . ': response');
        same($effects, array_values(array_map(static fn ($current, $prior) => $current - $prior,
            $GLOBALS['fixture_counts'], $before)), $name . ': database, lookup or link effects');
        $GLOBALS['fixture_checks']++;
    }

    function issue_proof(string $path): string
    {
        $before = $GLOBALS['fixture_counts'];
        $mints = $GLOBALS['fixture_minted'];
        $response = send($path, 'proof', '{}');
        same(200, $response->code, 'Proof issuance');
        same(['request_id', 'proof', 'expires_in'], array_keys($response->body), 'Proof contains unexpected data');
        same(900, $response->body['expires_in'], 'Proof duration');
        same(REQUEST_ID, $response->body['request_id'], 'Proof must use server-generated UUID');
        same(REQUEST_ID, explode('.', $response->body['proof'])[0], 'Proof UUID differs from generated UUID');
        same($mints + 1, $GLOBALS['fixture_minted'], 'Proof must call the random UUID generator once');
        same($before, $GLOBALS['fixture_counts'], 'Proof caused persistence or transport');
        $GLOBALS['fixture_checks']++;
        return json_encode(['proof' => $response->body['proof']], JSON_THROW_ON_ERROR);
    }

    require __DIR__ . '/../../staging-lab/fixtures/bsre-enquiries/includes/protocol.php';
    require __DIR__ . '/regional-receipt-recovery-wordpress.php';

    $fixture_routes = [];
    $fixture_counts = ['database' => 0, 'lookup' => 0, 'link' => 0];
    $fixture_checks = 0;
    $fixture_minted = 0;
    $fixture_published = true;
    $wpdb = new SyntheticDatabase();
    $_COOKIE = [Intake\OFFPLAN_COUNTRY_COOKIE => SESSION];

    Regional\register_routes();
    same([], $fixture_routes, 'Recovery routes register without review opt-in');
    check_response('default off', fn () => Regional\handle(request_for(FRENCH_PATH, 'proof', '{}'), FRENCH_PATH, 'proof'), 404, UNKNOWN);
    define('BSRE_REGIONAL_RECEIPT_RECOVERY_REVIEW_ENABLED', true);
    Regional\register_routes();
    same([], $fixture_routes, 'Recovery routes register without the country map');
    define('BSRE\Enquiries\OFFPLAN_COUNTRY_PATHS', [
        '/off-plan-dubai-en-de/' => 'en-DE', GERMAN_PATH => 'de-DE', '/off-plan-dubai-en-fr/' => 'en-FR', FRENCH_PATH => 'fr-FR',
        '/off-plan-dubai-en-tw/' => 'en-TW', TAIWAN_PATH => 'zh-Hant-TW', '/off-plan-dubai-ar-ae/' => 'ar-AE',
        '/off-plan-dubai-hi-in/' => 'hi-IN',
    ]);
    Regional\register_routes();
    $expected = [];
    foreach (array_keys(Intake\OFFPLAN_COUNTRY_PATHS) as $path) {
        foreach (['proof', 'status'] as $operation) $expected[] = '/bsre/v1/offplan-country/' . trim($path, '/') . '/receipt-recovery/' . $operation;
    }
    same($expected, array_keys($fixture_routes), 'Recovery registered extra or missing routes');
    foreach ($fixture_routes as $route) same('POST', $route['methods'], 'Unexpected registered method');
    $fixture_checks++;

    check_response('GET proof', fn () => send(FRENCH_PATH, 'proof', '{}', ['method' => 'GET']), 404, UNKNOWN);
    check_response('unsupported India English alias', fn () => Regional\handle(
        request_for('/off-plan-dubai-en-in/', 'proof', '{}'), '/off-plan-dubai-en-in/', 'proof'), 404, UNKNOWN);
    check_response('caller-selected UUID', fn () => send(FRENCH_PATH, 'proof', json_encode(['request_id' => OTHER_ID])), 400, UNKNOWN);
    same(0, $fixture_minted, 'An unauthorized request minted a proof');
    check_response('wrong REST context', fn () => send(FRENCH_PATH, 'proof', '{}', [
        'route' => '/bsre/v1/offplan-country/off-plan-dubai-fr-fr/lead']), 503, ['code' => 'NOT_CONFIGURED']);
    check_response('foreign origin', fn () => send(FRENCH_PATH, 'proof', '{}', [
        'origin' => 'https://other.invalid']), 403, ['code' => 'CSRF_FAILED']);
    check_response('wrong media type', fn () => send(FRENCH_PATH, 'proof', '{}', [
        'content-type' => 'text/plain']), 415, ['code' => 'UNSUPPORTED_MEDIA_TYPE']);
    $fixture_published = false;
    check_response('unpublished country binding', fn () => send(FRENCH_PATH, 'proof', '{}'), 503, ['code' => 'NOT_CONFIGURED']);
    $fixture_published = true;
    $_COOKIE = ['__Host-bsre_session' => SESSION];
    check_response('general cookie only', fn () => send(FRENCH_PATH, 'proof', '{}'), 403, UNKNOWN);
    $_COOKIE = [Intake\OFFPLAN_COUNTRY_COOKIE => SESSION, '__Host-bsre_session' => OTHER_SESSION];
    check_response('general CSRF salt', fn () => send(FRENCH_PATH, 'proof', '{}', [
        'token' => Intake\csrf_token(SESSION, time() - 3, SECRET)]), 403, UNKNOWN);
    check_response('other country CSRF salt', fn () => send(FRENCH_PATH, 'proof', '{}', [
        'token' => Intake\csrf_token(SESSION, time() - 3, Intake\offplan_country_csrf_salt(TAIWAN_PATH))]), 403, UNKNOWN);

    $frenchProof = issue_proof(FRENCH_PATH);
    $wpdb->capture = capture(FRENCH_PATH);
    check_response('same country linked denial', fn () => send(FRENCH_PATH, 'status', $frenchProof), 200, ACCEPTED, [1, 0, 0]);
    check_response('other country proof rejected before capture access', fn () => send(TAIWAN_PATH, 'status', $frenchProof), 200, UNKNOWN);
    $_COOKIE[Intake\OFFPLAN_COUNTRY_COOKIE] = OTHER_SESSION;
    check_response('other session with its own valid route token', fn () => send(FRENCH_PATH, 'status', $frenchProof, [
        'token' => Intake\csrf_token(OTHER_SESSION, time() - 3, Intake\offplan_country_csrf_salt(FRENCH_PATH))]), 200, UNKNOWN);
    $_COOKIE[Intake\OFFPLAN_COUNTRY_COOKIE] = SESSION;

    $wpdb->capture = capture(TAIWAN_PATH, true);
    check_response('genuine proof for wrong-country pending row', fn () => send(FRENCH_PATH, 'status', $frenchProof), 200, UNKNOWN, [1, 0, 0]);
    $wpdb->capture = capture(TAIWAN_PATH);
    check_response('genuine proof for wrong-country linked row', fn () => send(FRENCH_PATH, 'status', $frenchProof), 200, UNKNOWN, [1, 0, 0]);
    $wpdb->capture = ['request_id' => OTHER_ID] + capture(FRENCH_PATH);
    check_response('genuine proof for wrong row UUID', fn () => send(FRENCH_PATH, 'status', $frenchProof), 200, UNKNOWN, [1, 0, 0]);
    $wpdb->capture = capture(FRENCH_PATH, true);
    check_response('receiver status opt-in absent', fn () => send(FRENCH_PATH, 'status', $frenchProof), 200, UNKNOWN, [1, 0, 0]);
    define('BSRE_RECEIPT_STATUS_ENABLED', true);
    check_response('owned pending status lookup and link', fn () => send(FRENCH_PATH, 'status', $frenchProof), 200, ACCEPTED, [1, 1, 1]);
    check_response('already linked no extra lookup', fn () => send(FRENCH_PATH, 'status', $frenchProof), 200, ACCEPTED, [1, 0, 0]);
    $wpdb->capture = capture(TAIWAN_PATH, true);
    check_response('wrong-country pending with upstream enabled', fn () => send(FRENCH_PATH, 'status', $frenchProof), 200, UNKNOWN, [1, 0, 0]);

    $germanProof = issue_proof(GERMAN_PATH);
    $wpdb->capture = capture(GERMAN_PATH, true, true);
    check_response('original German notice owns the staged grant', fn () => send(GERMAN_PATH, 'status', $germanProof), 200, ACCEPTED, [1, 1, 1]);
    $wpdb->capture = ['notice_version' => 'other-country-notice'] + capture(GERMAN_PATH, true, true);
    check_response('different original notice owns no German receipt', fn () => send(GERMAN_PATH, 'status', $germanProof), 200, UNKNOWN, [1, 0, 0]);

    echo json_encode(['regional_receipt_recovery' => 'PASS', 'checks' => $fixture_checks,
        'configured_routes' => count($fixture_routes), 'synthetic_status_lookups' => $fixture_counts['lookup'],
        'synthetic_receipt_links' => $fixture_counts['link']], JSON_THROW_ON_ERROR) . PHP_EOL;
}
