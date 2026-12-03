<?php
declare(strict_types=1);

namespace BSRE\RegionalReceiptRecovery;

use BSRE\Enquiries as Intake;
use BSRE\ReceiptRecovery as Receipt;

require_once __DIR__ . '/receipt-recovery-wordpress.php';

function enabled(): bool
{
    return defined('BSRE_REGIONAL_RECEIPT_RECOVERY_REVIEW_ENABLED')
        && BSRE_REGIONAL_RECEIPT_RECOVERY_REVIEW_ENABLED === true
        && defined('BSRE\Enquiries\OFFPLAN_COUNTRY_PATHS');
}

function register_routes(): void
{
    if (enabled()) register_country_routes(array_keys(Intake\OFFPLAN_COUNTRY_PATHS));
}

function register_mounted_routes(): void
{
    if (!enabled()) return;
    $paths = ['/off-plan-dubai-fr-fr/', '/off-plan-dubai-zh-hant-tw/'];
    if (defined('BSRE_PAID_LOCALE_RECEIPT_RECOVERY_REVIEW_ENABLED')
        && BSRE_PAID_LOCALE_RECEIPT_RECOVERY_REVIEW_ENABLED === true) {
        array_push($paths, '/off-plan-dubai-de-de/', '/off-plan-dubai-en-de/',
            '/off-plan-dubai-en-fr/', '/off-plan-dubai-en-tw/');
    }
    register_country_routes($paths);
}

function register_country_routes(array $paths): void
{
    foreach ($paths as $path) {
        if (!isset(Intake\OFFPLAN_COUNTRY_PATHS[$path])) continue;
        foreach (['proof', 'status'] as $operation) {
            register_rest_route('bsre/v1', Intake\offplan_country_rest_suffix($path, 'receipt-recovery/' . $operation), [
                'methods' => 'POST',
                'permission_callback' => '__return_true',
                'callback' => static fn (\WP_REST_Request $request) => handle($request, $path, $operation),
            ]);
        }
    }
}

function owns_capture(array $row, string $id, string $path): bool
{
    if (($row['request_id'] ?? null) !== $id
        || !isset($row['notice_version'], $row['known'], $row['ad_measurement'], $row['eligible'], $row['subject_key'])) {
        return false;
    }
    if (Intake\offplan_country_ad_owns_capture($row, $path)) return true;
    // Match the intake-only marker assigned by the original country transport.
    $marker = substr(hash_hmac('sha256', 'bsre-offplan-country-receipt-v1|' . $path . '|' . $id, wp_salt('auth')), 0, 32);
    return $row['subject_key'] === '' && in_array($row['known'], [0, '0'], true)
        && in_array($row['eligible'], [0, '0'], true) && hash_equals($marker, (string) ($row['decision_version'] ?? ''));
}

function handle(\WP_REST_Request $request, string $path, string $operation): \WP_REST_Response
{
    $unknown = ['status' => 'UNCONFIRMED'];
    if (!enabled() || !isset(Intake\OFFPLAN_COUNTRY_PATHS[$path])
        || !in_array($operation, ['proof', 'status'], true) || $request->get_method() !== 'POST') {
        return Intake\response(404, $unknown);
    }
    $guard = Intake\offplan_country_transport_guard($request, $path, 'receipt-recovery/' . $operation);
    if ($guard !== null) return $guard;
    $now = time();
    $session = $_COOKIE[Intake\OFFPLAN_COUNTRY_COOKIE] ?? '';
    if (!is_string($session) || !preg_match('/\A[a-f0-9]{64}\z/', $session)
        || !Intake\valid_csrf((string) $request->get_header('x-bsre-csrf'), $session, Intake\offplan_country_csrf_salt($path), $now)) {
        return Intake\response(403, $unknown);
    }
    $raw = $request->get_body();
    $body = strlen($raw) <= 256 ? json_decode($raw, false, 3) : null;
    if (!$body instanceof \stdClass || ($operation === 'proof' ? get_object_vars($body) !== []
        : array_keys(get_object_vars($body)) !== ['proof'] || !is_string($body->proof))) {
        return Intake\response(400, $unknown);
    }
    $ip = Intake\client_address();
    if (!$ip || Intake\limited('regional-receipt-recovery:' . $ip, 60, 30)
        || Intake\limited('regional-receipt-recovery-session:' . $session, 60, 15)) {
        return Intake\response(429, $unknown);
    }
    // Country pages share a transport cookie. Bind proof independently to the path.
    $secret = hash_hmac('sha256', 'bsre-regional-receipt-recovery-v1|' . $path, wp_salt('auth'));
    if ($operation === 'proof') {
        $id = wp_generate_uuid4();
        return Intake\response(200, ['request_id' => $id, 'proof' => Receipt\issue($id, $session, $secret, $now),
            'expires_in' => Receipt\RECOVERY_SECONDS]);
    }
    return Intake\response(200, Receipt\recover($body->proof, $session, $secret, $now, static function (string $id) use ($path) {
        global $wpdb;
        $table = $wpdb->prefix . 'bsre_consent_captures';
        $row = $wpdb->get_row($wpdb->prepare(
            "SELECT request_id,fingerprint,state,delivery_pending,lead_id,event_id,decision_version,notice_version,"
            . "subject_key,known,ad_measurement,eligible FROM {$table} WHERE request_id=%s LIMIT 1", $id
        ), ARRAY_A);
        // Establish ownership before any upstream lookup or native receipt link.
        return is_array($row) && owns_capture($row, $id, $path) ? Receipt\resolve_pending_capture($row) : null;
    }));
}
