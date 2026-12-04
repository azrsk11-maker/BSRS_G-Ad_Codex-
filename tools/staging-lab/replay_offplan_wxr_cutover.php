<?php
/** Import the exact #347 draft-only exchange into the disposable stock cutover fixture. */
declare(strict_types=1);

function verify(bool $ok, string $reason): void {
    if (!$ok) throw new RuntimeException($reason);
}

set_exception_handler(static function (Throwable $error): void {
    fwrite(STDERR, $error->getMessage() . PHP_EOL);
    exit(1);
});

verify(PHP_SAPI === 'cli' && $argc === 2 && $argv[1] === '0.2.12' && realpath(getcwd()) === __DIR__
    && realpath((string) ini_get('open_basedir')) === __DIR__
    && realpath((string) php_ini_loaded_file()) === __DIR__ . DIRECTORY_SEPARATOR . 'fixture-php.ini'
    && !ini_get('allow_url_fopen') && !ini_get('allow_url_include') && !function_exists('stream_socket_client')
    && !function_exists('mail') && !extension_loaded('curl') && !extension_loaded('mysqli'), 'Fixture PHP boundary');

const WXR_PIN = '2078eda381b832145743009177f42f21f2ac51d6e490927238966f53773511b3';
const MANIFEST_PIN = '9b7a39f24383feaad0a83c2dee65d045d9ba4037de00a31bc6c538486c2c8887';
const IMPORTER_PIN = 'd1b4d5c516351a5433fd98a58e1ff965c7822048d63de38840b6c7c506f422a6';

function pinned_file(string $name, string $pin): string {
    $file = __DIR__ . DIRECTORY_SEPARATOR . $name;
    verify(is_file($file) && !is_link($file) && realpath($file) === $file && hash_file('sha256', $file) === $pin,
        'Pinned fixture input changed: ' . $name);
    return $file;
}

$exchange = pinned_file('offplan-review.xml', WXR_PIN);
$manifestFile = pinned_file('offplan-review.json', MANIFEST_PIN);
$importerArchive = pinned_file('wordpress-importer.zip', IMPORTER_PIN);
$manifest = json_decode(file_get_contents($manifestFile), true, 16, JSON_THROW_ON_ERROR);
verify($manifest['schema'] === 'bsre.offplan.notice-staging.v1' && count($manifest['drafts']) === 9
    && $manifest['draft_creation_authorized'] === false && $manifest['publication_authorized'] === false
    && $manifest['ads_or_tracking_change_authorized'] === false, 'Draft-only review scope changed');
$rows = array_column($manifest['drafts'], null, 'slug');
verify(count($rows) === 9, 'Repeated review slug');
$raw = file_get_contents($exchange);
verify(!str_contains($raw, '<!DOCTYPE'), 'Unexpected exchange document type');
$xml = simplexml_load_string($raw, SimpleXMLElement::class, LIBXML_NONET | LIBXML_NOERROR | LIBXML_NOWARNING);
verify($xml instanceof SimpleXMLElement && count($xml->channel->item) === count($rows), 'Unexpected exchange scope');
$sourceIds = [];
foreach ($xml->channel->item as $item) {
    $fields = $item->children('wp', true);
    $slug = (string) $fields->post_name;
    $row = $rows[$slug] ?? null;
    $sourceId = (int) (string) $fields->post_id;
    verify($row !== null && !isset($sourceIds[$slug]) && $sourceId > 0 && !in_array($sourceId, $sourceIds, true)
        && (string) $fields->post_type === 'page' && (string) $fields->status === 'draft'
        && (string) $fields->post_parent === '0' && (string) $fields->post_date === $row['fixture_post_date']
        && (string) $item->title === $row['editor_title']
        && hash('sha256', (string) $item->children('content', true)->encoded) === $row['editor_body_sha256'],
        'Unexpected exact draft record in exchange');
    $sourceIds[$slug] = $sourceId;
}

$GLOBALS['bsre_import_transport_attempts'] = 0;
foreach (['pre_http_request', 'pre_wp_mail'] as $hook) {
    $GLOBALS['wp_filter'][$hook][PHP_INT_MIN][] = [
        'function' => static function () use ($hook) {
            ++$GLOBALS['bsre_import_transport_attempts'];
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
verify($wp_version === '7.1.5' && DB_HOST === 'NO_NETWORK_SQLITE'
    && get_class($wpdb) === 'WP_SQLite_DB' && $wpdb->prefix === 'local_fixture_'
    && realpath(DB_PATH) === __DIR__ . DIRECTORY_SEPARATOR . 'renderer.synthetic.sqlite'
    && BSRE\Enquiries\PLUGIN_VERSION === $argv[1] && WP_HTTP_BLOCK_EXTERNAL && DISABLE_WP_CRON
    && !wp_doing_cron() && !is_multisite() && !is_user_logged_in(), 'Fixture WordPress boundary');

$protected = [
    26750 => ['enquire', 'publish'],
    26751 => ['enquire/off-plan', 'publish'],
    26865 => ['off-plan-dubai-en-in', 'draft'],
    26866 => ['property-enquiry-privacy-notice', 'publish'],
];
foreach ($protected as $id => [$path, $status]) {
    $post = get_post($id);
    verify($post instanceof WP_Post && $post->post_type === 'page' && $post->post_status === $status
        && get_page_uri($post) === $path, 'Protected fixture page preimage changed');
}
foreach ($rows as $slug => $row) {
    verify(get_page_by_path($slug, OBJECT, ['page', 'attachment']) === null, 'Proposed fixture route already occupied');
}

function post_snapshot(): array {
    global $wpdb;
    $snapshot = [];
    foreach ($wpdb->get_col("SELECT ID FROM {$wpdb->posts} ORDER BY ID") as $id) {
        $post = get_post((int) $id);
        verify($post instanceof WP_Post, 'Fixture post snapshot unavailable');
        $snapshot[(int) $id] = $post->to_array();
    }
    return $snapshot;
}

$before = post_snapshot();
$userIds = get_users(['fields' => 'ID', 'orderby' => 'ID']);
$activePlugins = get_option('active_plugins');
$admin = get_users(['role' => 'administrator', 'number' => 2]);
verify(count($admin) === 1, 'Fixture administrator unavailable');
$unpack = __DIR__ . '/isolated-wordpress-importer';
verify(!file_exists($unpack), 'Fixture importer path already occupied');
(new PharData($importerArchive))->extractTo($unpack);
define('WP_LOAD_IMPORTERS', true);
require_once ABSPATH . 'wp-admin/includes/admin.php';
require $unpack . '/wordpress-importer/wordpress-importer.php';
add_filter('import_allow_create_users', '__return_false');
add_filter('import_allow_fetch_attachments', '__return_false');
$_POST['imported_authors'] = ['isolated-reviews'];
$_POST['user_map'] = [$admin[0]->ID];
wp_set_current_user($admin[0]->ID);
ob_start();
try {
    verify(current_user_can('import') && current_user_can('unfiltered_html'), 'Fixture import permission unavailable');
    $importer = new WP_Import();
    $importer->fetch_attachments = false;
    $importer->import($exchange, ['rewrite_urls' => false]);
} finally {
    ob_end_clean();
    wp_set_current_user(0);
}

$subjects = [];
$newIds = [];
foreach ($rows as $slug => $row) {
    $id = $row['proposal_id'];
    $post = get_page_by_path($slug, OBJECT, 'page');
    verify($post instanceof WP_Post && !isset($before[$post->ID]) && !in_array($post->ID, $newIds, true)
        && $post->post_status === 'draft' && (int) $post->post_parent === 0 && $post->post_password === ''
        && (int) $post->post_author === (int) $admin[0]->ID && get_page_uri($post) === $slug
        && $post->post_title === $row['editor_title'] && $post->post_date === $row['fixture_post_date']
        && hash('sha256', $post->post_title) === $row['editor_title_sha256']
        && hash('sha256', $post->post_content) === $row['editor_body_sha256'] && get_page_template_slug($post) === ''
        && get_post_meta($post->ID, 'bsre_review_locale', true) === $id, 'Imported draft details changed: ' . $id);
    verify(!is_user_logged_in() && !(new WP_Query(['pagename' => $slug]))->have_posts(), 'Anonymous draft visibility changed');
    $newIds[] = $post->ID;
    $subjects[$id] = ['fixture_id' => $post->ID, 'source_fixture_id' => $sourceIds[$slug], 'route' => $row['path'],
        'slug' => $slug, 'locale' => $row['locale'], 'kind' => $row['kind'], 'title_sha256' => $row['editor_title_sha256'],
        'body_sha256' => $row['editor_body_sha256'], 'status' => $post->post_status, 'template' => 'default'];
}
$after = post_snapshot();
foreach ($newIds as $id) unset($after[$id]);
verify($before === $after && count($newIds) === 9 && get_users(['fields' => 'ID', 'orderby' => 'ID']) === $userIds
    && get_option('active_plugins') === $activePlugins && $GLOBALS['bsre_import_transport_attempts'] === 0,
    'Import changed protected fixture records or attempted transport');

$noticeBindings = [];
foreach ($rows as $row) {
    if ($row['kind'] !== 'landing') continue;
    $localized = !str_starts_with($row['locale'], 'en-');
    $noticeId = $localized ? $subjects['notice:' . $row['locale']]['fixture_id'] : 26866;
    $notice = get_post($noticeId);
    verify($notice instanceof WP_Post && '/' . get_page_uri($notice) . '/' === $row['notice_path']
        && $notice->post_status === ($localized ? 'draft' : 'publish'), 'Native notice pairing changed');
    $id = $row['proposal_id'];
    $noticeBindings[$id] = ['landing_path' => $row['path'], 'landing_fixture_id' => $subjects[$id]['fixture_id'],
        'notice_path' => $row['notice_path'], 'notice_fixture_id' => $noticeId,
        'notice_kind' => $localized ? 'localized_draft' : 'existing_english_control'];
}
verify(count($noticeBindings) === 6, 'Missing native notice bindings');
echo json_encode(['status' => 'MATCHED_ISOLATED_NINE_DRAFT_NATIVE_IMPORT', 'wxr_sha256' => WXR_PIN,
    'manifest_sha256' => MANIFEST_PIN, 'importer_sha256' => IMPORTER_PIN, 'subjects' => $subjects,
    'notice_bindings' => $noticeBindings, 'control_rows_unchanged' => true, 'anonymous_query_exclusions' => count($newIds),
    'external_transport_attempts' => $GLOBALS['bsre_import_transport_attempts']], JSON_THROW_ON_ERROR), PHP_EOL;
