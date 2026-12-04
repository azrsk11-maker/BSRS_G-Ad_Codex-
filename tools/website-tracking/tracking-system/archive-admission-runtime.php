<?php
declare(strict_types=1);

namespace BSRE\Enquiries;

use BSRE\ReceiptRecovery as Receipt;
use BSRE\RetentionAdmission as Admission;

if (!defined('ABSPATH')) exit;
require_once __DIR__ . '/retention-admission-crypto.php';
require_once __DIR__ . '/retention-admission-status.php';

function archive_admission_enabled(): bool {
    return defined('BSRE_RETENTION_ADMISSION_ENABLED') && BSRE_RETENTION_ADMISSION_ENABLED === true;
}

function archive_admission_context(array $body): array {
    if (archive_admission_enabled()) $body['retention_admission'] = 'ENFORCED';
    return $body;
}

function archive_admission_session(string $session, string $scope): string {
    return $scope === '' ? $session : hash_hmac('sha256', 'bsre-country-admission-session-v1|' . $scope, $session);
}

function archive_admission_issue(\WP_REST_Request $request, string $cookie, string $salt, string $scope = ''): \WP_REST_Response {
    if (!archive_admission_enabled() || !ready()) return reply(503, 'NOT_CONFIGURED');
    if (!same_origin_request($request)) return reply(403, 'CSRF_FAILED');
    if (!preg_match('~^application/json(?:\s*;\s*charset=utf-8)?$~iD', (string) $request->get_header('content-type'))) return reply(415, 'UNSUPPORTED_MEDIA_TYPE');
    if ($request->get_body() !== '{}') return reply(400, 'INVALID_CONTEXT');
    $session = $_COOKIE[$cookie] ?? '';
    if (!is_string($session) || !valid_csrf((string) $request->get_header('x-bsre-csrf'), $session, $salt, time())) return reply(403, 'CSRF_FAILED');
    $ip = client_address();
    if (!$ip || limited('admission-minute:' . $ip, 60, 5) || limited('admission-hour:' . $ip, 3600, 30)
        || limited('admission-session:' . $session, 3600, 20)) return reply(429, 'RATE_LIMITED', true);
    try {
        $id = wp_generate_uuid4();
        $proof = Admission\sign_new_request($id, archive_admission_session($session, $scope), BSRE_LEAD_HMAC_SECRET, Admission\configuration(), time());
        return response(200, ['request_id' => $id, 'admission' => $proof]);
    } catch (\Throwable $error) {
        return reply(503, 'ADMISSION_UNCONFIRMED', true);
    }
}

function archive_admission_input(\WP_REST_Request $request, string $session, string $requestId, string $scope = ''): ?array {
    if (!archive_admission_enabled()) return null;
    $session = archive_admission_session($session, $scope);
    $header = (string) $request->get_header('x-bsre-admission');
    $proof = null;
    if ($header !== '' && strlen($header) <= 1024) {
        try {
            $candidate = json_decode($header, true, 8, JSON_THROW_ON_ERROR);
            if (is_array($candidate) && Admission\valid_proof($candidate, $requestId, $session, BSRE_LEAD_HMAC_SECRET, Admission\configuration(), time(), false)) {
                $proof = $candidate;
            }
        } catch (\Throwable $error) {
            // An existing matching capture can still use same-ID recovery.
        }
    }
    return ['request_id' => $requestId, 'session' => $session, 'proof' => $proof];
}

// Called under the capture transaction, after checking for an existing row.
function archive_admission_require_new_capture(array $capture): void {
    $admission = $capture['_retention_admission'] ?? null;
    if (!is_array($admission) || $admission['request_id'] !== $capture['request_id']
        || !Admission\valid_proof($admission['proof'], $capture['request_id'], $admission['session'],
            BSRE_LEAD_HMAC_SECRET, Admission\configuration(), time(), true)) {
        throw new \RuntimeException('ADMISSION_REQUIRED');
    }
}

function archive_admission_wire(string $raw, ?array $admission): array {
    $wire = envelope($raw, BSRE_LEAD_HMAC_SECRET, (int) floor(microtime(true) * 1000));
    if ($admission !== null && $admission['proof'] !== null) $wire['admission'] = $admission['proof'];
    return $wire;
}

function archive_admission_local_receipt_current(array $row): bool {
    if (!archive_admission_enabled()) return true;
    try {
        $requestId = $row['request_id'];
        $wire = wp_json_encode(Receipt\status_request($requestId, BSRE_LEAD_HMAC_SECRET, (int) floor(microtime(true) * 1000)));
        if (!is_string($wire)) return false;
        $result = send_envelope(BSRE_LEAD_RECEIVER_URL, $wire);
        if (is_wp_error($result) || wp_remote_retrieve_response_code($result) !== 200) return false;
        $receipt = Receipt\status_receipt(json_decode(wp_remote_retrieve_body($result), false, 8, JSON_THROW_ON_ERROR), $requestId);
        return $receipt !== null && $receipt['lead_id'] === $row['lead_id'] && $receipt['event_id'] === $row['event_id'];
    } catch (\Throwable $error) {
        return false;
    }
}

// Scoped reload recovery is appended only to the German receipt review archive.
require_once __DIR__ . '/retention-admission-recovery.php';

const ARCHIVE_RECEIPT_RECOVERY_PATH = '/off-plan-dubai-de-de/';
const ARCHIVE_RECEIPT_RECOVERY_PHASE = 'receipt-recovery/status';

function archive_receipt_recovery_enabled(string $path): bool {
    return $path === ARCHIVE_RECEIPT_RECOVERY_PATH && archive_admission_enabled()
        && defined('BSRE_ARCHIVE_ADMISSION_RECEIPT_RECOVERY_ENABLED') && BSRE_ARCHIVE_ADMISSION_RECEIPT_RECOVERY_ENABLED === true;
}

function archive_receipt_recovery_secret(string $path): string {
    return hash_hmac('sha256', 'bsre-regional-receipt-recovery-v1|' . $path, wp_salt('auth'));
}

function archive_receipt_recovery_key(string $path, string $session): string {
    return hash_hmac('sha256', 'bsre-archive-receipt-seal-v1|' . origin(home_url('/')) . '|' . $path
        . '|' . hash('sha256', $session), wp_salt('auth'), true);
}

function archive_receipt_recovery_encode(string $bytes): string {
    return rtrim(strtr(base64_encode($bytes), '+/', '-_'), '=');
}

/** Seal the existing signed recovery proof for this exact admission UUID. */
function archive_receipt_recovery_issue(string $request, string $session, string $path, int $now): string {
    $proof = Receipt\issue($request, $session, archive_receipt_recovery_secret($path), $now);
    $nonce = random_bytes(SODIUM_CRYPTO_SECRETBOX_NONCEBYTES);
    return archive_receipt_recovery_encode($nonce
        . sodium_crypto_secretbox($proof, $nonce, archive_receipt_recovery_key($path, $session)));
}

function archive_receipt_recovery_open(string $token, string $session, string $path): ?string {
    if (!preg_match('/\A[A-Za-z0-9_-]{32,256}\z/D', $token)) return null;
    $raw = base64_decode(strtr($token, '-_', '+/'), true);
    if (!is_string($raw) || archive_receipt_recovery_encode($raw) !== $token
        || strlen($raw) <= SODIUM_CRYPTO_SECRETBOX_NONCEBYTES + SODIUM_CRYPTO_SECRETBOX_MACBYTES) return null;
    $nonce = substr($raw, 0, SODIUM_CRYPTO_SECRETBOX_NONCEBYTES);
    $proof = sodium_crypto_secretbox_open(substr($raw, SODIUM_CRYPTO_SECRETBOX_NONCEBYTES), $nonce,
        archive_receipt_recovery_key($path, $session));
    return is_string($proof) ? $proof : null;
}

function archive_receipt_recovery_owns(array $row, string $id, string $path): bool {
    if (($row['request_id'] ?? null) !== $id) return false;
    if (offplan_country_ad_owns_capture($row, $path)) return true;
    $marker = substr(hash_hmac('sha256', 'bsre-offplan-country-receipt-v1|' . $path . '|' . $id, wp_salt('auth')), 0, 32);
    return $row['subject_key'] === '' && in_array($row['known'], [0, '0'], true)
        && in_array($row['eligible'], [0, '0'], true) && hash_equals($marker, (string) ($row['decision_version'] ?? ''));
}

function archive_receipt_recovery_lookup(string $id, string $path): ?array {
    global $wpdb;
    $table = $wpdb->prefix . 'bsre_consent_captures';
    $row = $wpdb->get_row($wpdb->prepare(
        "SELECT request_id,fingerprint,state,delivery_pending,lead_id,event_id,decision_version,notice_version,"
        . "subject_key,known,ad_measurement,eligible FROM {$table} WHERE request_id=%s LIMIT 1", $id
    ), ARRAY_A);
    if (!is_array($row) || !archive_receipt_recovery_owns($row, $id, $path)
        || !in_array($row['state'], ['STAGED', 'ACCEPTED'], true)
        || !in_array($row['delivery_pending'], [0, '0', 1, '1'], true)
        || !preg_match('/\A[0-9a-f]{64}\z/D', $row['fingerprint'] ?? '')
        || !is_string($row['lead_id']) || !is_string($row['event_id'])
        || (($row['lead_id'] === '') !== ($row['event_id'] === ''))
        || ($row['state'] === 'ACCEPTED' && $row['lead_id'] === '')) return null;

    $wire = wp_json_encode(Receipt\status_request($id, BSRE_LEAD_HMAC_SECRET, (int) floor(microtime(true) * 1000)));
    if (!is_string($wire)) return null;
    $result = send_envelope(BSRE_LEAD_RECEIVER_URL, $wire);
    if (is_wp_error($result) || wp_remote_retrieve_response_code($result) !== 200) return null;
    $receipt = Receipt\status_receipt(json_decode(wp_remote_retrieve_body($result), false, 8, JSON_THROW_ON_ERROR), $id);
    if ($receipt === null || ($row['lead_id'] !== ''
        && ($receipt['lead_id'] !== $row['lead_id'] || $receipt['event_id'] !== $row['event_id']))) return null;

    if ($row['state'] === 'ACCEPTED' && in_array($row['delivery_pending'], [0, '0'], true)) return $row;
    return consent_repository()->link($id, $row['fingerprint'], $receipt['lead_id'], $receipt['event_id']);
}

function archive_receipt_recovery_status(\WP_REST_Request $request): \WP_REST_Response {
    $path = ARCHIVE_RECEIPT_RECOVERY_PATH;
    $unknown = ['status' => 'UNCONFIRMED'];
    if (!archive_receipt_recovery_enabled($path) || $request->get_method() !== 'POST') return response(404, $unknown);
    if ($guard = offplan_country_transport_guard($request, $path, ARCHIVE_RECEIPT_RECOVERY_PHASE)) {
        return response($guard->get_status(), $unknown);
    }
    $session = $_COOKIE[OFFPLAN_COUNTRY_COOKIE] ?? '';
    $now = time();
    if (!is_string($session) || !valid_csrf((string) $request->get_header('x-bsre-csrf'), $session,
        offplan_country_csrf_salt($path), $now)) return response(403, $unknown);
    try {
        $raw = $request->get_body();
        $body = strlen($raw) <= 272 ? consent_choice_object($raw) : null;
        if (!$body instanceof \stdClass || array_keys(get_object_vars($body)) !== ['proof'] || !is_string($body->proof)) {
            return response(400, $unknown);
        }
    } catch (\Throwable $error) {
        return response(400, $unknown);
    }
    $ip = client_address();
    if (!$ip || limited('regional-receipt-recovery:' . $ip, 60, 30)
        || limited('regional-receipt-recovery-session:' . $session, 60, 15)) return response(429, $unknown);
    try {
        $proof = archive_receipt_recovery_open($body->proof, $session, $path);
        if ($proof === null) return response(200, $unknown);
        return response(200, Receipt\recover($proof, $session, archive_receipt_recovery_secret($path), $now,
            static fn (string $id) => archive_receipt_recovery_lookup($id, $path)));
    } catch (\Throwable $error) {
        return response(200, $unknown);
    }
}

function archive_receipt_recovery_register(): void {
    $path = ARCHIVE_RECEIPT_RECOVERY_PATH;
    if (!archive_receipt_recovery_enabled($path)) return;
    register_rest_route('bsre/v1', offplan_country_rest_suffix($path, ARCHIVE_RECEIPT_RECOVERY_PHASE), [
        'methods' => 'POST', 'permission_callback' => '__return_true',
        'callback' => __NAMESPACE__ . '\\archive_receipt_recovery_status',
    ]);
}
add_action('rest_api_init', __NAMESPACE__ . '\\archive_receipt_recovery_register');
