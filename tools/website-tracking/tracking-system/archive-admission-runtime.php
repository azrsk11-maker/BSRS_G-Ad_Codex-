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
