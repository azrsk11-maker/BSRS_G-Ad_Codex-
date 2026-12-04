<?php
namespace BSRE\Enquiries;
if (!defined('ABSPATH')) exit;

const OFFPLAN_GERMAN_PAGE = '/off-plan-dubai-de-de/';
const OFFPLAN_GERMAN_WITHDRAWAL = '/offplan-country/off-plan-dubai-de-de/ad-withdraw';

/** Use the existing durable preference even if the intake session or Ads binding is gone. */
function offplan_german_withdrawal_identity(): ?array {
    if (!is_ssl() || !real_estate_home(home_url('/'))) return null;
    $id = offplan_country_owned_page(OFFPLAN_GERMAN_PAGE);
    if (!$id || get_post_status($id) !== 'publish' || owned_parent_url(get_permalink($id), OFFPLAN_GERMAN_PAGE) === '') return null;
    $scope = offplan_country_ad_scope_salt(OFFPLAN_GERMAN_PAGE, $id);
    $cookie = $_COOKIE[offplan_country_ad_cookie(OFFPLAN_GERMAN_PAGE, 'pref')] ?? null;
    $opaque = consent_cookie_subject($cookie, $scope, time());
    if ($opaque === null) return null;
    return [
        'id' => $id,
        'key' => hash_hmac('sha256', 'bsre-country-ads-subject-v2|' . $opaque, $scope),
        'csrf_salt' => hash_hmac('sha256', 'bsre-german-withdrawal-csrf-v1', $scope),
    ];
}

function offplan_german_withdrawal_config(array $scope): array {
    if ($scope['path'] !== OFFPLAN_GERMAN_PAGE || ($scope['country_preview_only'] ?? false)
        || ($_SERVER['REQUEST_METHOD'] ?? '') !== 'GET' || is_preview() || !is_page()) return [];
    $identity = offplan_german_withdrawal_identity();
    if ($identity === null || managed_native_page_id(get_queried_object_id()) !== $identity['id']) return [];
    $endpoint = owned_parent_url(rest_url('bsre/v1' . OFFPLAN_GERMAN_WITHDRAWAL), '/wp-json/bsre/v1' . OFFPLAN_GERMAN_WITHDRAWAL);
    $script = owned_parent_asset('offplan-german-withdrawal.js');
    if ($endpoint === '' || $script === '') return [];
    return ['endpoint' => $endpoint, 'script' => $script, 'token' => consent_csrf($identity['key'], time(), $identity['csrf_salt'])];
}

function offplan_german_withdrawal_markup(array $document): string {
    $config = $document['german_withdrawal'] ?? [];
    if (!$config) return '';
    return '<aside id="bsre-german-withdrawal" class="bsre-consent-panel" lang="de-DE" aria-labelledby="bsre-german-withdrawal-title"'
        . ' data-endpoint="' . esc_url($config['endpoint']) . '" data-csrf="' . esc_attr($config['token']) . '">'
        . '<h2 id="bsre-german-withdrawal-title">Anzeigenmessung</h2><p>Die Anzeigenmessung ist hier derzeit deaktiviert. Sie können Ihre gespeicherte Einwilligung widerrufen.</p>'
        . '<button type="button">Anzeigenmessung widerrufen</button><p role="status"></p></aside>'
        . '<script nonce="' . esc_attr($document['nonce']) . '" src="' . esc_url($config['script'] . '?ver=' . PLUGIN_VERSION) . '" defer></script>';
}

function offplan_german_withdrawal_receive(\WP_REST_Request $request): \WP_REST_Response {
    if (($_SERVER['REQUEST_METHOD'] ?? '') !== 'POST' || $request->get_route() !== '/bsre/v1' . OFFPLAN_GERMAN_WITHDRAWAL
        || !same_origin_request($request)) return reply(403, 'CONSENT_CSRF_FAILED');
    if (!preg_match('~^application/json(?:\s*;\s*charset=utf-8)?$~iD', (string) $request->get_header('content-type'))) return reply(415, 'UNSUPPORTED_MEDIA_TYPE');
    if ($request->get_body() !== '{}') return reply(400, 'CONSENT_INVALID');
    $identity = offplan_german_withdrawal_identity();
    $now = time();
    if ($identity === null || !valid_consent_csrf((string) $request->get_header('x-bsre-csrf'), $identity['key'], $now, $identity['csrf_salt'])) {
        return reply(403, 'CONSENT_CSRF_FAILED');
    }
    if (limited('german-withdrawal:' . $identity['key'], 60, 20)) return reply(429, 'RATE_LIMITED', true);
    try {
        $store = consent_repository();
        $notice = offplan_country_ad_notice(OFFPLAN_GERMAN_PAGE);
        $row = $store->current($identity['key']);
        if (!$row || $row['notice_version'] !== $notice) return reply(409, 'CONSENT_UNAVAILABLE');
        $denied = $store->choose($identity['key'], ['analytics' => false, 'ad_measurement' => false], $notice, $now);
        if ($denied['notice_version'] !== $notice || (int) $denied['ad_measurement'] !== 0
            || (int) $denied['analytics'] !== 0 || (int) $denied['personalization'] !== 0
            || (int) $denied['uncertain'] !== 0) return reply(503, 'CONSENT_UNAVAILABLE');
        return response(200, ['ok' => true, 'measurement_eligible' => false]);
    } catch (\Throwable $e) { return reply(503, 'CONSENT_UNAVAILABLE'); }
}

add_action('rest_api_init', function (): void {
    register_rest_route('bsre/v1', OFFPLAN_GERMAN_WITHDRAWAL, [
        'methods' => 'POST', 'permission_callback' => '__return_true',
        'callback' => __NAMESPACE__ . '\\offplan_german_withdrawal_receive',
    ]);
});
