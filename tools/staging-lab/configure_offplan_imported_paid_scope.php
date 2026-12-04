<?php
/** Apply or restore the Ads-only profile in the disposable #348 fixture. */
declare(strict_types=1);

use BSRE\Enquiries as Enquiries;

const OPTION = 'bsre_measurement_settings_v1';
const AD_BINDING = 'BSRE_OFFPLAN_COUNTRY_ADVERTISING_BINDING';
const NOTICE_BINDING = 'BSRE_OFFPLAN_LOCAL_PRIVACY_PAGE_IDS';
const COUNTRY_AD_LOCALES = ['de-DE', 'en-DE', 'en-FR', 'en-TW'];
const INTAKE_ONLY_LOCALES = ['fr-FR', 'zh-Hant-TW'];

function verify(bool $ok, string $reason): void {
    if (!$ok) throw new RuntimeException($reason);
}

set_exception_handler(static function (Throwable $error): void {
    fwrite(STDERR, $error->getMessage() . PHP_EOL);
    exit(1);
});

verify(PHP_SAPI === 'cli' && $argc === 2 && in_array($argv[1], ['enable', 'restore'], true)
    && realpath(getcwd()) === __DIR__ && realpath((string) ini_get('open_basedir')) === __DIR__
    && realpath((string) php_ini_loaded_file()) === __DIR__ . DIRECTORY_SEPARATOR . 'fixture-php.ini'
    && !ini_get('allow_url_fopen') && !ini_get('allow_url_include') && !function_exists('stream_socket_client')
    && !function_exists('socket_create') && !function_exists('proc_open') && !function_exists('mail')
    && !extension_loaded('curl') && !extension_loaded('mysqli'), 'Fixture PHP boundary');

$GLOBALS['bsre_paid_transport_attempts'] = 0;
foreach (['pre_http_request', 'pre_wp_mail'] as $hook) {
    $GLOBALS['wp_filter'][$hook][PHP_INT_MIN][] = [
        'function' => static function () use ($hook) {
            ++$GLOBALS['bsre_paid_transport_attempts'];
            return $hook === 'pre_wp_mail' ? false : new WP_Error('isolated_fixture', 'External transport disabled.');
        },
        'accepted_args' => 0,
    ];
}
$_SERVER = array_merge($_SERVER, [
    'HTTP_HOST' => 'blackswanrealestate.ae', 'SERVER_NAME' => 'blackswanrealestate.ae',
    'SERVER_PORT' => '443', 'HTTPS' => 'on', 'REQUEST_METHOD' => 'GET', 'REQUEST_URI' => '/',
    'PHP_SELF' => '/index.php', 'SCRIPT_NAME' => '/index.php', 'QUERY_STRING' => '',
    'SERVER_ADDR' => '127.0.0.1', 'REMOTE_ADDR' => '127.0.0.1', 'BSRE_LOCAL_CGI' => '1',
]);
define('BSRE_PHONE_CUTOVER_CLI', true);
require __DIR__ . '/wp/wp-load.php';
verify($wp_version === '7.1.5' && DB_HOST === 'NO_NETWORK_SQLITE' && get_class($wpdb) === 'WP_SQLite_DB'
    && $wpdb->prefix === 'local_fixture_' && realpath(DB_PATH) === __DIR__ . DIRECTORY_SEPARATOR . 'renderer.synthetic.sqlite'
    && Enquiries\PLUGIN_VERSION === '0.2.35' && WP_HTTP_BLOCK_EXTERNAL && DISABLE_WP_CRON
    && !wp_doing_cron() && !is_multisite() && home_url('/') === 'https://blackswanrealestate.ae/', 'Fixture WordPress boundary');

function read_fixture_file(string $path): string {
    verify(is_file($path) && !is_link($path) && realpath($path) === $path, 'Fixture input is not an owned file');
    $bytes = file_get_contents($path);
    verify(is_string($bytes), 'Fixture input could not be read');
    return $bytes;
}

function check_page(array $row, string $path, ?string $body = null): int {
    $id = $row['id'] ?? null;
    $post = is_int($id) && $id > 0 ? get_post($id) : null;
    verify($post instanceof WP_Post && $post->post_status === 'publish' && $post->post_type === 'page'
        && (int) $post->post_parent === 0 && $post->post_name === $row['slug'] && $post->post_password === ''
        && '/' . get_page_uri($id) . '/' === $path && get_page_template_slug($post) === ''
        && $post->post_title === $row['title'] && $post->post_content === ($body ?? $row['body']),
        'Published fixture page does not match the imported plan: ' . $path);
    return $id;
}

function measurement_row(): array {
    global $wpdb;
    $row = $wpdb->get_row($wpdb->prepare("SELECT option_id,option_value,autoload FROM {$wpdb->options} WHERE option_name=%s", OPTION), ARRAY_A);
    verify(is_array($row) && is_string($row['option_value']), 'Synthetic measurement option missing');
    return $row;
}

function row_sha256(array $row): string { return hash('sha256', serialize($row)); }

function replace_fixture_config(string $path, string $expected, string $replacement): void {
    verify(read_fixture_file($path) === $expected, 'Fixture configuration changed before write');
    $next = $path . '.paid-profile-next';
    $stream = fopen($next, 'xb');
    verify(is_resource($stream), 'Fixture configuration scratch path occupied');
    try {
        verify(fwrite($stream, $replacement) === strlen($replacement) && fflush($stream), 'Fixture configuration write failed');
    } finally {
        fclose($stream);
    }
    try {
        verify(rename($next, $path), 'Fixture configuration replacement failed');
    } finally {
        if (file_exists($next)) unlink($next);
    }
    verify(read_fixture_file($path) === $replacement, 'Fixture configuration readback differs');
}

function save_measurement(array $value, string $expectedHash): void {
    update_option(OPTION, $value);
    verify(get_option(OPTION) === $value && row_sha256(measurement_row()) === $expectedHash,
        'Synthetic measurement option readback differs');
}

$planBytes = read_fixture_file(__DIR__ . DIRECTORY_SEPARATOR . 'plan.json');
$plan = json_decode($planBytes, true, 24, JSON_THROW_ON_ERROR);
$landings = array_column($plan['landings'], null, 'locale');
$notices = array_column($plan['localized_notices'], null, 'locale');
verify(count($plan['landings']) === 7 && count($landings) === 7
    && count($plan['localized_notices']) === 3 && count($notices) === 3, 'Unexpected imported fixture scope');
$paid = ['/enquire/off-plan/' => 26751];
$canonical = get_post(26751);
verify($canonical instanceof WP_Post && $canonical->post_type === 'page' && $canonical->post_status === 'publish'
    && (int) $canonical->post_parent === 26750 && $canonical->post_password === ''
    && get_page_uri($canonical->ID) === 'enquire/off-plan', 'Canonical UAE fixture control changed');
$paid['/off-plan-dubai-en-in/'] = check_page($landings['en-IN'], '/off-plan-dubai-en-in/');
verify($paid['/off-plan-dubai-en-in/'] === 26865, 'India native alias fixture control changed');
$english = $plan['english'];
verify(check_page($english, '/property-enquiry-privacy-notice/', $english['published_body']) === 26866,
    'English disclosure fixture control changed');
$country = $intakeOnly = $noticeIds = [];
foreach ([...COUNTRY_AD_LOCALES, ...INTAKE_ONLY_LOCALES] as $locale) {
    $path = '/off-plan-dubai-' . strtolower($locale) . '/';
    $id = check_page($landings[$locale], $path);
    verify(Enquiries\offplan_country_native_page($path) === $id, 'Published native country intake binding changed');
    if (in_array($locale, COUNTRY_AD_LOCALES, true)) {
        $country[$path] = $paid[$path] = $id;
    } else {
        $intakeOnly[$path] = $id;
    }
    if (isset($notices[$locale])) {
        $noticePath = '/property-enquiry-privacy-notice-' . strtolower($locale) . '/';
        $noticeIds[$path] = check_page($notices[$locale], $noticePath);
    }
}
$nativeBindings = get_option('bsre_offplan_country_page_ids_v1');
verify(is_array($nativeBindings) && count($nativeBindings) === 6 && !array_diff_assoc($country + $intakeOnly, $nativeBindings)
    && defined(NOTICE_BINDING) && is_array(constant(NOTICE_BINDING)) && count(constant(NOTICE_BINDING)) === 3
    && !array_diff_assoc($noticeIds, constant(NOTICE_BINDING)) && count($noticeIds) === 3
    && count(array_unique([...array_values($paid), ...array_values($intakeOnly), ...array_values($noticeIds), 26866])) === 12,
    'Unexpected native fixture page or notice identity scope');

$mode = $argv[1];
$config = __DIR__ . DIRECTORY_SEPARATOR . 'wp' . DIRECTORY_SEPARATOR . 'wp-config.php';
$preimage = __DIR__ . DIRECTORY_SEPARATOR . 'paid-profile-preimage.json';
$configBytes = read_fixture_file($config);
verify(preg_match('/\A<\?php\r?\n/', $configBytes, $opening) === 1, 'Fixture configuration opening changed');
$entries = [];
foreach ($country as $path => $id) $entries[] = "'$path' => $id";
$line = "define('" . AD_BINDING . "', [" . implode(', ', $entries) . "]);" . substr($opening[0], 5);
$settings = get_option(OPTION);
verify(is_array($settings) && Enquiries\measurement_settings() === $settings && $settings['ads_send_to'] !== '',
    'Reviewed synthetic Ads destination is unavailable');
$rawRow = measurement_row();
$enabled = ['enabled' => true, 'analytics_enabled' => false, 'advertising_enabled' => true];
$disabled = array_fill_keys(array_keys($enabled), false);
$restored = false;
if ($mode === 'enable') {
    verify(!defined(AD_BINDING) && !str_contains($configBytes, AD_BINDING)
        && array_replace($disabled, array_intersect_key($settings, $disabled)) === $disabled, 'Paid profile preimage is not disabled');
    $enabledConfig = $opening[0] . $line . substr($configBytes, strlen($opening[0]));
    $enabledSettings = array_replace($settings, $enabled);
    $enabledRow = array_replace($rawRow, ['option_value' => serialize($enabledSettings)]);
    $pins = ['plan_sha256' => hash('sha256', $planBytes), 'country_ads_bindings' => $country,
        'config_sha256' => hash('sha256', $configBytes), 'enabled_config_sha256' => hash('sha256', $enabledConfig),
        'option_sha256' => row_sha256($rawRow), 'enabled_option_sha256' => row_sha256($enabledRow)];
    $bytes = json_encode($pins, JSON_THROW_ON_ERROR) . PHP_EOL;
    $record = fopen($preimage, 'xb');
    verify(is_resource($record), 'Paid profile preimage already exists');
    try {
        verify(fwrite($record, $bytes) === strlen($bytes) && fflush($record), 'Paid profile preimage write failed');
    } finally {
        fclose($record);
    }
    replace_fixture_config($config, $configBytes, $enabledConfig);
    try {
        save_measurement($enabledSettings, $pins['enabled_option_sha256']);
    } catch (Throwable $error) {
        save_measurement($settings, $pins['option_sha256']);
        replace_fixture_config($config, $enabledConfig, $configBytes);
        throw $error;
    }
} else {
    $pins = json_decode(read_fixture_file($preimage), true, 8, JSON_THROW_ON_ERROR);
    verify(defined(AD_BINDING) && constant(AD_BINDING) === $country && $pins['country_ads_bindings'] === $country
        && $pins['plan_sha256'] === hash('sha256', $planBytes) && str_starts_with($configBytes, $opening[0] . $line)
        && $pins['enabled_config_sha256'] === hash('sha256', $configBytes)
        && $pins['enabled_option_sha256'] === row_sha256($rawRow)
        && array_replace($enabled, array_intersect_key($settings, $enabled)) === $enabled, 'Enabled paid profile drifted before restore');
    $originalConfig = $opening[0] . substr($configBytes, strlen($opening[0] . $line));
    $originalSettings = array_replace($settings, $disabled);
    verify($pins['config_sha256'] === hash('sha256', $originalConfig)
        && $pins['option_sha256'] === row_sha256(array_replace($rawRow, ['option_value' => serialize($originalSettings)])),
        'Exact paid profile preimage cannot be reconstructed');
    save_measurement($originalSettings, $pins['option_sha256']);
    replace_fixture_config($config, $configBytes, $originalConfig);
    $restored = true;
}

verify($GLOBALS['bsre_paid_transport_attempts'] === 0, 'Paid profile attempted external transport');
echo json_encode(['status' => 'MATCHED_ISOLATED_PAID_PROFILE', 'action' => $mode,
    'country_ads_bindings' => $restored ? [] : $country, 'paid_routes' => $paid, 'intake_only_routes' => $intakeOnly,
    'measurement' => ($restored ? $disabled : $enabled) + ['personalization' => false], 'preimage_restored' => $restored,
    'config_sha256' => hash_file('sha256', $config), 'option_sha256' => row_sha256(measurement_row()),
    'external_transport_attempts' => 0], JSON_THROW_ON_ERROR), PHP_EOL;
