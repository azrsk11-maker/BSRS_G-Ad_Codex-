<?php
declare(strict_types=1);

namespace BSRE\IndiaReceiptRecovery;

use BSRE\Enquiries as Intake;
use BSRE\ReceiptRecovery as Receipt;

require_once __DIR__ . '/receipt-recovery-wordpress.php';

const REST_PREFIX = '/india/receipt-recovery/';
const PAGE_PROOF_SECONDS = 7200;

function enabled(): bool
{
    return defined('BSRE_INDIA_RECEIPT_RECOVERY_REVIEW_ENABLED')
        && BSRE_INDIA_RECEIPT_RECOVERY_REVIEW_ENABLED === true;
}

function register_routes(): void
{
    if (!enabled()) return;
    foreach (['proof', 'status'] as $operation) {
        register_rest_route('bsre/v1', REST_PREFIX . $operation, [
            'methods' => 'POST',
            'permission_callback' => '__return_true',
            'callback' => static fn (\WP_REST_Request $request) => handle($request, $operation),
        ]);
    }
}

/** The REST request has no frontend WordPress query object. Confirm the static binding. */
function live_page(): bool
{
    $id = Intake\INDIA_OFFPLAN_PAGE_ID;
    $slug = Intake\INDIA_OFFPLAN_PAGE_SLUG;
    $path = Intake\INDIA_OFFPLAN_PAGE_PATH;
    return get_post_type($id) === 'page' && get_post_status($id) === 'publish'
        && get_page_template_slug($id) === '' && in_array(get_post_field('post_parent', $id, 'raw'), [0, '0'], true)
        && get_post_field('post_password', $id, 'raw') === '' && get_post_field('post_name', $id, 'raw') === $slug
        && get_page_uri($id) === $slug && Intake\owned_parent_url(get_permalink($id), $path) !== ''
        && Intake\registered_service_page_id('off-plan') === 26751
        && (Intake\live_paths()['off-plan'] ?? '') === '/enquire/off-plan/'
        && Intake\offplan_india_source() !== null;
}

/** The rendered page enables the mint only. Receipt authority still requires the intake session. */
function page_proof(int $issued): string
{
    $claim = Intake\INDIA_OFFPLAN_PAGE_ID . '|' . Intake\INDIA_OFFPLAN_PAGE_PATH . '|' . $issued;
    return $issued . '.' . hash_hmac('sha256', 'bsre-india-receipt-page-v1|' . $claim, wp_salt('auth'));
}

function valid_page_proof(string $token, int $now): bool
{
    if (!preg_match('/\A([1-9][0-9]{0,10})\.[0-9a-f]{64}\z/', $token, $parts)) return false;
    $issued = (int) $parts[1];
    return $issued <= $now && $now - $issued < PAGE_PROOF_SECONDS && hash_equals(page_proof($issued), $token);
}

function secret(): string
{
    return hash_hmac('sha256', 'bsre-india-receipt-session-v1|' . Intake\INDIA_OFFPLAN_PAGE_PATH, wp_salt('auth'));
}

function scope_marker(string $id, string $fingerprint, int $createdAt): string
{
    return hash_hmac('sha256', "bsre-india-receipt-capture-v1|{$id}|{$fingerprint}|{$createdAt}", wp_salt('auth'));
}

function capture_table(): string
{
    global $wpdb;
    return $wpdb->prefix . 'bsre_consent_captures';
}

/** Existing retention readers require the exact original capture columns. */
function transactional_scope_storage(): bool
{
    global $wpdb;
    return (int) $wpdb->get_var($wpdb->prepare(
        'SELECT COUNT(*) FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()'
        . " AND ENGINE='InnoDB' AND TABLE_NAME IN (%s,%s)",
        capture_table(), Intake\table_name()
    )) === 2;
}

/** Called after normal intake authorization and validation, only for the off-plan body. */
function capture_scope(\WP_REST_Request $request, string $id, string $session): string
{
    if (!enabled() || $request->get_route() !== '/bsre/v1/lead') return '';
    $proof = (string) $request->get_header('x-bsre-india-receipt-proof');
    if (strlen($proof) > 113 || !str_starts_with($proof, $id . '.')
        || !preg_match('/\A([1-9][0-9]{0,10})\.([0-9a-f]{64})\z/', substr($proof, strlen($id) + 1), $parts)) return '';
    $now = time();
    [, $issued, $mac] = $parts;
    $valid = (int) $issued <= $now && $now - (int) $issued < Receipt\RECOVERY_SECONDS
        && hash_equals(Receipt\signature($id . '.' . $issued, $session, secret()), $mac);
    return $valid && live_page() && transactional_scope_storage() ? 'en-IN' : '';
}

/** Called inside the transaction only for a freshly inserted capture. */
function record_scope(string $id, string $fingerprint, int $createdAt, int $connectionId): void
{
    global $wpdb;
    // The existing counter table is an expiring cache. This marker namespace
    // stores a keyed digest only and shares the existing bounded expiry cleanup.
    $table = Intake\table_name();
    // wpdb can reconnect and replay on disconnect. A fresh connection cannot
    // attach authority to an intake transaction that no longer exists.
    $inserted = $wpdb->query($wpdb->prepare(
        "INSERT INTO {$table} (bucket,hits,expires_at) SELECT %s,1,%d WHERE CONNECTION_ID()=%d",
        scope_marker($id, $fingerprint, $createdAt), $createdAt + Receipt\RECOVERY_SECONDS, $connectionId
    ));
    if ($inserted !== 1) throw new \RuntimeException('India receipt scope could not be recorded');
}

function handle(\WP_REST_Request $request, string $operation): \WP_REST_Response
{
    global $wpdb;
    $unknown = ['status' => 'UNCONFIRMED'];
    if (!enabled() || !in_array($operation, ['proof', 'status'], true)
        || $request->get_route() !== '/bsre/v1' . REST_PREFIX . $operation || $request->get_method() !== 'POST') {
        return Intake\response(404, $unknown);
    }
    $now = time();
    $session = $_COOKIE[Intake\COOKIE] ?? '';
    if (!Intake\same_origin_request($request) || !is_string($session) || !preg_match('/\A[a-f0-9]{64}\z/', $session)
        || !Intake\valid_csrf((string) $request->get_header('x-bsre-csrf'), $session, wp_salt('auth'), $now)) {
        return Intake\response(403, $unknown);
    }
    $key = $operation === 'proof' ? 'page_proof' : 'proof';
    $raw = $request->get_body();
    $body = strlen($raw) <= 256 && preg_match('~\Aapplication/json(?:\s*;\s*charset=utf-8)?\z~i',
        (string) $request->get_header('content-type')) ? json_decode($raw, false, 3) : null;
    if (!$body instanceof \stdClass || array_keys(get_object_vars($body)) !== [$key] || !is_string($body->$key)) {
        return Intake\response(400, $unknown);
    }
    $ip = Intake\client_address();
    if (!$ip || Intake\limited('india-receipt-recovery:' . $ip, 60, 30)
        || Intake\limited('india-receipt-recovery-session:' . $session, 60, 15)) {
        return Intake\response(429, $unknown);
    }
    if (!Intake\ready() || !live_page()) return Intake\response(404, $unknown);
    if ($operation === 'proof') {
        if (!valid_page_proof($body->page_proof, $now)) return Intake\response(403, $unknown);
        if (!transactional_scope_storage()) return Intake\response(503, $unknown);
        $id = wp_generate_uuid4();
        return Intake\response(200, ['request_id' => $id, 'proof' => Receipt\issue($id, $session, secret(), $now),
            'expires_in' => Receipt\RECOVERY_SECONDS]);
    }
    return Intake\response(200, Receipt\recover($body->proof, $session, secret(), $now, static function (string $id) use ($now, $wpdb) {
        $table = capture_table();
        $row = $wpdb->get_row($wpdb->prepare(
            "SELECT request_id,fingerprint,created_at,state,delivery_pending,lead_id,event_id FROM {$table} WHERE request_id=%s LIMIT 1", $id
        ), ARRAY_A);
        if (!is_array($row) || ($row['request_id'] ?? null) !== $id
            || !preg_match('/\A[0-9a-f]{64}\z/', $row['fingerprint'] ?? '') || (int) ($row['created_at'] ?? 0) <= 0) return null;
        $markers = Intake\table_name();
        // A marker authorizes only this exact incarnation of the capture.
        $marker = $wpdb->get_var($wpdb->prepare(
            "SELECT hits FROM {$markers} WHERE bucket=%s AND expires_at>%d LIMIT 1",
            scope_marker($id, $row['fingerprint'], (int) $row['created_at']), $now
        ));
        if (!in_array($marker, [1, '1'], true)) return null;
        return Receipt\resolve_pending_capture($row);
    }));
}
