<?php
/**
 * Plugin Name: Black Swan Native Landing Forms
 * Description: Hash-bound shared English and German off-plan intake. Measurement remains off.
 * Version: 0.1.0
 * Requires PHP: 8.1
 */
namespace BSRE\NativeForms;
use BSRE\Enquiries as E;
if (!defined('ABSPATH')) exit;

function pages(): array {
    static $pages;
    if ($pages !== null) return $pages;
    $raw = @file_get_contents(__DIR__ . '/native-pages.json');
    $parsed = is_string($raw) ? json_decode($raw, true) : null;
    $pages = is_array($parsed) && isset($parsed['en'], $parsed['de']) ? $parsed : [];
    return $pages;
}
function dependency(): bool {
    return defined('BSRE\\Enquiries\\PLUGIN_VERSION') && E\PLUGIN_VERSION === '0.2.12'
        && function_exists('BSRE\\Enquiries\\ready') && function_exists('BSRE\\Enquiries\\consent_repository');
}
function page(string $key): int {
    $p = pages()[$key] ?? null;
    if (!is_array($p) || !is_int($p['id'] ?? null) || $p['id'] <= 0
        || !in_array($key, ['en', 'de'], true) || !preg_match('/^[a-f0-9]{64}$/D', $p['source_sha256'] ?? '')) return 0;
    $id = $p['id'];
    if (get_post_type($id) !== 'page' || get_post_field('post_name', $id, 'raw') !== $p['slug']
        || get_page_uri($id) !== $p['slug'] || !in_array(get_post_field('post_parent', $id, 'raw'), [0, '0'], true)
        || get_post_field('post_password', $id, 'raw') !== '') return 0;
    $body = get_post_field('post_content', $id, 'raw');
    return is_string($body) && hash_equals($p['source_sha256'], hash('sha256', $body)) ? $id : 0;
}
function live(string $key): bool {
    $id = page($key);
    $p = pages()[$key] ?? [];
    return dependency() && $id > 0 && defined('BSRE_NATIVE_FORMS_ENABLED') && BSRE_NATIVE_FORMS_ENABLED === true
        && get_post_status($id) === 'publish' && is_ssl() && E\real_estate_home(home_url('/'))
        && E\owned_parent_url(get_permalink($id), '/' . $p['slug'] . '/') !== ''
        && E\owned_parent_url(E\privacy_url()) !== '' && E\ready();
}
function suffix(string $key, string $phase): string { return '/native-offplan/' . $key . '/' . $phase; }
function cookie_name(string $key): string { return '__Host-bsre_native_' . $key; }
function salt(string $key): string { return hash_hmac('sha256', 'bsre-native-intake-v1|' . $key, wp_salt('auth')); }
function guard($request, string $key, string $phase) {
    if (!isset(pages()[$key]) || !live($key) || $request->get_route() !== '/bsre/v1' . suffix($key, $phase)) return E\reply(503, 'NOT_CONFIGURED');
    if (!E\same_origin_request($request)) return E\reply(403, 'CSRF_FAILED');
    if (!preg_match('~^application/json(?:\s*;\s*charset=utf-8)?$~iD', (string) $request->get_header('content-type'))) return E\reply(415, 'UNSUPPORTED_MEDIA_TYPE');
    return null;
}
function context($request, string $key) {
    if ($bad = guard($request, $key, 'context')) return $bad;
    if ($request->get_body() !== '{}') return E\reply(400, 'INVALID_CONTEXT');
    $ip = E\client_address();
    if (!$ip || E\limited('native-context:' . $ip, 60, 30)) return E\reply(429, 'RATE_LIMITED', true);
    $session = $_COOKIE[cookie_name($key)] ?? '';
    if (!is_string($session) || !preg_match('/^[a-f0-9]{64}$/D', $session)) {
        try { $session = bin2hex(random_bytes(32)); } catch (\Throwable $e) { return E\reply(503, 'NOT_CONFIGURED'); }
    }
    if (headers_sent() || !setcookie(cookie_name($key), $session, ['expires' => time() + 7200, 'path' => '/', 'secure' => true, 'httponly' => true, 'samesite' => 'Strict'])) return E\reply(503, 'NOT_CONFIGURED');
    return E\response(200, ['csrf_token' => E\csrf_token($session, time(), salt($key)),
        'expires_in' => 7200, 'minimum_delay_ms' => 2100, 'measurement_eligible' => false]);
}
/** Unknown, intake-only capture. Never reads or upgrades an advertising preference. */
function stage(string $raw, string $key, bool $retry): array {
    $empty = ['recorded' => false, 'conflict' => false, 'row' => null, 'repository' => null];
    try {
        $p = json_decode($raw, false, 16, JSON_THROW_ON_ERROR);
        $repo = E\consent_repository();
        $version = substr(hash_hmac('sha256', 'bsre-native-intake-v1|' . $key . '|' . strtolower($p->request_id), wp_salt('auth')), 0, 32);
        $row = $repo->stage(['request_id' => strtolower($p->request_id), 'fingerprint' => hash('sha256', $raw),
            'subject_key' => '', 'original_revision' => 0, 'decision_version' => $version,
            'notice_version' => E\CONSENT_NOTICE_VERSION, 'analytics' => 0, 'ad_measurement' => 0,
            'preference_expires_at' => 0, 'eligible' => 0, 'known' => 0, 'created_at' => time(), 'uncertain' => $retry ? 1 : 0]
            + E\consent_capture_clicks($p, false, time()));
        if (!hash_equals($version, (string) ($row['decision_version'] ?? '')) || ($row['subject_key'] ?? null) !== ''
            || (int) ($row['known'] ?? -1) !== 0 || (int) ($row['eligible'] ?? -1) !== 0) throw new \DomainException();
        return ['recorded' => true, 'conflict' => false, 'row' => $row, 'repository' => $repo];
    } catch (\DomainException $e) { $empty['conflict'] = true; return $empty; }
    catch (\Throwable $e) { return $empty; }
}
function receive($request, string $key) {
    if ($bad = guard($request, $key, 'lead')) return $bad;
    $raw = $request->get_body();
    if (strlen($raw) > 18000) return E\reply(413, 'PAYLOAD_TOO_LARGE');
    $session = $_COOKIE[cookie_name($key)] ?? '';
    if (!is_string($session) || !E\valid_csrf((string) $request->get_header('x-bsre-csrf'), $session, salt($key), time())) return E\reply(403, 'CSRF_FAILED');
    $ip = E\client_address();
    if (!$ip || E\limited('submit-minute:' . $ip, 60, 5) || E\limited('submit-hour:' . $ip, 3600, 30)
        || E\limited('submit-session:' . $session, 3600, 20)) return E\reply(429, 'RATE_LIMITED', true);
    if (!E\validate_payload($raw, home_url('/'), ['off-plan' => '/enquire/off-plan/'])) return E\reply(400, 'VALIDATION_FAILED');
    $p = json_decode($raw);
    if ($p->role !== 'off_plan' || ($p->campaign ?? null) !== pages()[$key]['campaign']
        || ($p->attribution->first ?? null) !== null || ($p->attribution->last ?? null) !== null
        || !in_array($request->get_header('x-bsre-consent-decision'), [null, '', 'none'], true)) return E\reply(400, 'VALIDATION_FAILED');
    $capture = stage($raw, $key, E\consent_request_is_retry($request));
    if ($capture['conflict']) return E\reply(409, 'REQUEST_ID_CONFLICT');
    if (!$capture['recorded']) return E\reply(503, 'ACCEPTANCE_UNCERTAIN_RETRY_SAME_ID', true);
    try {
        $outgoing = wp_json_encode(E\envelope($raw, BSRE_LEAD_HMAC_SECRET, (int) floor(microtime(true) * 1000)), JSON_UNESCAPED_SLASHES | JSON_UNESCAPED_UNICODE);
        $upstream = E\send_envelope(BSRE_LEAD_RECEIVER_URL, $outgoing);
        if (is_wp_error($upstream) || wp_remote_retrieve_response_code($upstream) !== 200) throw new \RuntimeException();
        [$status, $body] = E\receiver_result(json_decode(wp_remote_retrieve_body($upstream), false, 16, JSON_THROW_ON_ERROR));
        if ($status === 200 && ($body['accepted'] ?? false) === true) {
            if (!preg_match(E\UUID_V4, substr((string) ($body['lead_id'] ?? ''), 5))
                || !preg_match(E\UUID_V4, substr((string) ($body['event_id'] ?? ''), 4))) throw new \RuntimeException();
            $capture['repository']->link($capture['row']['request_id'], $capture['row']['fingerprint'], $body['lead_id'], $body['event_id']);
            $body['measurement'] = E\consent_denied_snapshot(); $body['measurement_eligible'] = false;
            return E\response(200, $body);
        }
        if ($status === 503) E\consent_mark_uncertain($capture);
        return E\response($status, $body);
    } catch (\Throwable $e) {
        E\consent_mark_uncertain($capture);
        return E\reply(503, 'ACCEPTANCE_UNCERTAIN_RETRY_SAME_ID', true);
    }
}
function raw_scope(): string {
    if (is_admin() || !is_ssl() || !in_array($_SERVER['REQUEST_METHOD'] ?? '', ['GET', 'HEAD'], true)
        || (defined('REST_REQUEST') && REST_REQUEST) || (defined('DOING_AJAX') && DOING_AJAX)) return '';
    $uri = $_SERVER['REQUEST_URI'] ?? '';
    if (!is_string($uri) || preg_match('/[\x00-\x20\x7f\\\\#]/', $uri)) return '';
    [$path, $query] = array_pad(explode('?', $uri, 2), 2, '');
    foreach (pages() as $key => $p) {
        if ($path === '/' . $p['slug'] . '/' || ($path === '/' && $query === 'page_id=' . $p['id'] . '&preview=true')) return $key;
    }
    return '';
}
function render(string $key): void {
    $p = pages()[$key]; $id = page($key);
    $preview = $id && is_preview() && current_user_can('edit_post', $id) && in_array(get_post_status($id), ['draft', 'publish'], true);
    $valid = dependency() && $id && is_page() && (int) get_queried_object_id() === $id;
    $active = $valid && !$preview && live($key);
    if (headers_sent()) { status_header(503); echo 'Enquiry page unavailable. Your details have not been sent.'; return; }
    nocache_headers(); header('X-Robots-Tag: noindex, nofollow', true); header('Referrer-Policy: no-referrer', true);
    if (!$valid || (!$preview && !$active)) { status_header(503); echo 'Enquiry page unavailable. Your details have not been sent.'; return; }
    $nonce = bin2hex(random_bytes(24));
    $base = E\owned_parent_url(plugin_dir_url(__FILE__));
    if ($base === '') { status_header(503); return; }
    $context = E\owned_parent_url(rest_url('bsre/v1' . suffix($key, 'context')));
    $lead = E\owned_parent_url(rest_url('bsre/v1' . suffix($key, 'lead')));
    header("Content-Security-Policy: default-src 'none'; base-uri 'none'; object-src 'none'; worker-src 'none'; form-action 'none'; frame-ancestors 'self'; script-src 'nonce-$nonce'; script-src-attr 'none'; style-src 'nonce-$nonce'; style-src-attr 'none'; img-src https://blackswanrealestate.ae/wp-content/uploads/2024/01/Black-Swan-1.png https://blackswanrealestate.ae/wp-content/uploads/2026/12/uae-dubai-skyline-sunset.jpg; connect-src " . ($active ? $context . ' ' . $lead : "'none'") . "; frame-src 'none'; font-src " . $base . "fonts/eb-garamond-latin.woff2 " . $base . "fonts/plus-jakarta-latin.woff2", true);
    if (($_SERVER['REQUEST_METHOD'] ?? '') === 'HEAD') return;
    $template = @file_get_contents(__DIR__ . '/pages/' . $key . '.html');
    if (!is_string($template) || !hash_equals($p['template_sha256'], hash('sha256', $template))) { status_header(503); echo 'Enquiry page unavailable.'; return; }
    $config = ['mode' => $active ? 'live' : 'draft', 'context' => $active ? $context : '', 'lead' => $active ? $lead : '', 'campaign' => $p['campaign']];
    echo '<!doctype html><html lang="' . esc_attr($key) . '"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>' . esc_html(get_the_title($id)) . '</title></head><body>';
    $draft_notice = $key === 'de' ? 'Unveröffentlichte Vorschau: Das Absenden ist deaktiviert.' : 'Unpublished preview: submissions are disabled.';
    echo str_replace(['%%NONCE%%', '%%BASE%%', '%%DRAFT_NOTICE%%'], [esc_attr($nonce), esc_url($base), $active ? '' : '<p class="bsl-preview-notice">' . $draft_notice . '</p>'], $template);
    echo '<script nonce="' . esc_attr($nonce) . '" type="application/json" id="bsre-native-config">' . wp_json_encode($config, JSON_HEX_TAG | JSON_HEX_AMP | JSON_HEX_APOS | JSON_HEX_QUOT) . '</script>';
    if ($active) echo '<script nonce="' . esc_attr($nonce) . '" src="' . esc_url($base . 'native-form.js') . '" defer></script>';
    echo '</body></html>';
}
add_action('rest_api_init', function (): void {
    foreach (['en', 'de'] as $key) foreach (['context', 'lead'] as $phase) {
        register_rest_route('bsre/v1', suffix($key, $phase), ['methods' => 'POST', 'permission_callback' => '__return_true',
            'callback' => static fn ($r) => $phase === 'context' ? context($r, $key) : receive($r, $key)]);
    }
});
add_action('template_redirect', function (): void { if (($key = raw_scope()) !== '') { render($key); exit; } }, -12000);
