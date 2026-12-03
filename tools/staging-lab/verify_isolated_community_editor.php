<?php
/** Store, render and undo exact community guide drafts inside a fresh SQLite WordPress fixture. */
if ($argc !== 7 || PHP_SAPI !== 'cli') {
    throw new RuntimeException('Pass stock core, SQLite driver, private input root, empty scratch, manifest and its SHA-256.');
}
[, $core, $sqlite, $input, $scratch, $manifestFile, $manifestPin] = $argv;
$started = microtime(true);

function verify(bool $condition, string $message): void {
    if (!$condition) {
        throw new RuntimeException($message);
    }
}

function exact(string $path, string $pin): string {
    $raw = file_get_contents($path);
    verify($raw !== false && hash('sha256', $raw) === $pin, 'Pinned input bytes changed.');
    return $raw;
}

function scopeBody(string $root, string $relative, string $pin): string {
    verify((bool) preg_match('~^[a-zA-Z0-9-]+/(?:COMMUNITY-[0-9]{3}/)?DRAFT\.private\.html$~D', $relative),
        'Invalid guide body path.');
    $path = realpath($root . DIRECTORY_SEPARATOR . $relative);
    verify($path !== false && is_file($path) && str_starts_with($path, $root . DIRECTORY_SEPARATOR),
        'Guide body is outside the private input directory.');
    return exact($path, $pin);
}

$scratch = realpath($scratch);
$input = realpath($input);
$core = realpath($core);
$sqlite = realpath($sqlite);
$transports = [
    'curl_exec', 'curl_multi_exec', 'fsockopen', 'pfsockopen', 'stream_socket_client',
    'socket_create', 'socket_connect', 'ftp_connect', 'mail', 'exec', 'shell_exec', 'system',
    'passthru', 'proc_open', 'popen',
];
verify($scratch !== false && $input !== false && $core !== false && $sqlite !== false &&
    is_dir($scratch) && scandir($scratch) === ['.', '..'] &&
    !filter_var(ini_get('allow_url_fopen'), FILTER_VALIDATE_BOOLEAN) &&
    !filter_var(ini_get('allow_url_include'), FILTER_VALIDATE_BOOLEAN) &&
    PDO::getAvailableDrivers() === ['sqlite'] && !extension_loaded('mysqli') &&
    !extension_loaded('ffi') && array_filter($transports, 'function_exists') === [],
    'A fresh SQLite-only fixture with external transports and process execution disabled is required.');
exact("$core/wp-settings.php", '2e3185ee44bcdd9d9c4bef8ce4891827711dec2b5d5d4c08c951738ccef51f8d');
exact($sqlite, 'db5f5b9b4bcbcf38dfb8baeefa8155a1f1fb96b77c90083a619524fbae9f9d42');
$manifest = json_decode(exact($manifestFile, $manifestPin), true, 20, JSON_THROW_ON_ERROR);
verify(is_array($manifest) && count($manifest) === 2 &&
    ($manifest['schema'] ?? null) === 'bsre-isolated-guide-editor-v1' &&
    is_array($manifest['subjects'] ?? null) && count($manifest['subjects']) > 0 &&
    count($manifest['subjects']) <= 300, 'Invalid guide manifest.');

$stageCtas = ['/enquire/resale/', '/enquire/off-plan/'];
$allowedPublishers = ['nshama.ae', 'nshamacommunity.ae', 'rta.ae'];
$guides = $routes = [];
foreach ($manifest['subjects'] as $id => $row) {
    verify((bool) preg_match('/^COMMUNITY-[0-9]{3}$/D', $id) && is_array($row) && count($row) === 4 &&
        is_string($row['route'] ?? null) && preg_match('~^/communities/[a-z0-9-]+/$~D', $row['route']) &&
        is_string($row['body_path'] ?? null) && is_string($row['body_sha256'] ?? null) &&
        is_array($row['links'] ?? null) && array_is_list($row['links']) && $row['links'] !== [],
        'Invalid guide subject or route.');
    verify(!isset($routes[$row['route']]), 'Guide routes must be unique.');
    $routes[$row['route']] = true;
    $ctas = [];
    foreach ($row['links'] as $link) {
        verify(is_string($link), 'Guide links must be strings.');
        $relative = str_starts_with($link, 'https://blackswanrealestate.ae/')
            ? substr($link, strlen('https://blackswanrealestate.ae')) : $link;
        if (in_array($relative, $stageCtas, true)) {
            $ctas[] = $relative;
            continue;
        }
        verify($id === 'COMMUNITY-009' && str_starts_with($link, 'https://') &&
            in_array(parse_url($link, PHP_URL_HOST), $allowedPublishers, true) &&
            parse_url($link, PHP_URL_USER) === null, 'Unexpected guide link.');
    }
    verify($ctas !== [] && count($ctas) === count(array_unique($ctas)), 'Unexpected stage enquiry links.');
    $body = scopeBody($input, $row['body_path'], $row['body_sha256']);
    verify(!preg_match('/<\s*(script|iframe|form|img|style|input|button)\b|\bon\w+=/i', $body),
        'Unexpected active or non-editorial markup.');
    $guides[$id] = $row + ['body' => $body, 'stage_ctas' => count($ctas)];
}

define('ABSPATH', rtrim($core, '/\\') . '/');
define('WP_CONTENT_DIR', "$scratch/wp-content");
define('WP_CONTENT_URL', 'http://bsre-guide-review.invalid/wp-content');
define('WP_HOME', 'http://bsre-guide-review.invalid');
define('WP_SITEURL', WP_HOME);
define('DB_NAME', 'synthetic_guide_review');
define('DB_USER', 'synthetic_sqlite');
define('DB_PASSWORD', '');
define('DB_HOST', 'NO_NETWORK_SQLITE');
define('DB_CHARSET', 'utf8mb4');
define('DB_COLLATE', '');
define('DB_PATH', "$scratch/editor.synthetic.sqlite");
define('DB_ENGINE', 'sqlite');
define('WP_HTTP_BLOCK_EXTERNAL', true);
define('DISABLE_WP_CRON', true);
define('WP_AUTO_UPDATE_CORE', false);
define('AUTOMATIC_UPDATER_DISABLED', true);
define('DISALLOW_FILE_MODS', true);
define('WP_INSTALLING', true);
$table_prefix = 'draft_guide_';
$GLOBALS['bsre_transport_attempts'] = 0;
foreach (['pre_http_request', 'pre_wp_mail'] as $hook) {
    $GLOBALS['wp_filter'][$hook][PHP_INT_MIN][] = [
        'function' => static function () use ($hook) {
            ++$GLOBALS['bsre_transport_attempts'];
            return $hook === 'pre_wp_mail' ? false : new WP_Error('isolated_fixture', 'External transport disabled.');
        },
        'accepted_args' => 0,
    ];
}
$_SERVER['HTTP_HOST'] = 'bsre-guide-review.invalid';
$_SERVER['SERVER_NAME'] = $_SERVER['HTTP_HOST'];
$_SERVER['REQUEST_URI'] = '/';
$_SERVER['REQUEST_METHOD'] = 'GET';
verify(mkdir(WP_CONTENT_DIR) && file_put_contents(WP_CONTENT_DIR . '/db.php',
    '<?php require ' . var_export($sqlite, true) . ';') !== false, 'Cannot prepare isolated content root.');

require ABSPATH . 'wp-settings.php';
require_once ABSPATH . 'wp-admin/includes/upgrade.php';
make_db_current_silent();
populate_options();
wp_installing(false);
verify($wp_version === '7.1.5' && file_exists(DB_PATH) && !is_multisite() && !is_user_logged_in(),
    'Unexpected local WordPress fixture.');
update_option('blogname', 'Isolated buyer guide review');
update_option('blog_public', '0');

function insertDraft(string $slug, int $parent, string $body): WP_Post {
    $id = wp_insert_post(wp_slash([
        'post_title' => $slug, 'post_name' => $slug, 'post_type' => 'page',
        'post_status' => 'draft', 'post_parent' => $parent, 'post_content' => $body,
    ]), true);
    verify(is_int($id) && $id > 0, 'Draft storage failed in the isolated fixture.');
    $stored = get_post($id);
    verify($stored instanceof WP_Post && $stored->post_content === $body && $stored->post_status === 'draft' &&
        $stored->post_parent === $parent && $stored->post_name === $slug, 'Stored draft bytes or identity changed.');
    return $stored;
}

$parent = insertDraft('communities', 0, '');
$control = insertDraft('unrelated-fixture-control', 0, '<p>Unrelated fixture draft.</p>');
$controlBytes = $control->post_content;
$subjects = $owned = [];
foreach ($guides as $guideId => $row) {
    $slug = basename($row['route']);
    verify(get_page_by_path(trim($row['route'], '/')) === null, 'Local guide route is already occupied.');
    $post = insertDraft($slug, $parent->ID, $row['body']);
    verify('/' . get_page_uri($post->ID) . '/' === $row['route'], 'Native parent and slug changed.');
    setup_postdata($post);
    $markup = apply_filters('the_content', $post->post_content);
    verify(trim($markup) !== '', 'Stored guide rendered empty.');
    $html = new WP_HTML_Tag_Processor($markup);
    $links = [];
    while ($html->next_tag('A')) {
        $links[] = $html->get_attribute('href');
    }
    verify($links === $row['links'], 'Rendered guide links differ from exact reviewed hrefs.');
    $anonymous = new WP_Query(['pagename' => trim($row['route'], '/')]);
    verify(!$anonymous->have_posts() && !is_user_logged_in(), 'Anonymous query exposed a local draft.');
    $owned[$post->ID] = $row['route'];
    $subjects[$guideId] = ['route' => $row['route'], 'body_sha256' => $row['body_sha256'],
        'rendered_links' => count($links), 'rendered_stage_ctas' => $row['stage_ctas']];
}
wp_reset_postdata();
$visible = get_posts(['post_type' => 'page', 'post_status' => 'publish', 'numberposts' => -1]);
verify($visible === [], 'Unexpected published fixture page.');

foreach ($owned as $draftId => $route) {
    $draft = get_post($draftId);
    verify($draft instanceof WP_Post && $draft->post_status === 'draft' && $draft->post_parent === $parent->ID &&
        '/' . get_page_uri($draftId) . '/' === $route, 'Rollback scope changed before deleting draft.');
    verify(wp_delete_post($draftId, true) instanceof WP_Post && get_post($draftId) === null &&
        get_page_by_path(trim($route, '/')) === null, 'Isolated draft rollback failed.');
}
$retained = get_posts(['post_type' => 'page', 'post_status' => 'any', 'numberposts' => -1, 'fields' => 'ids']);
sort($retained);
verify($retained === [$parent->ID, $control->ID] && get_post($control->ID)->post_content === $controlBytes &&
    get_post_status($parent->ID) === 'draft' && get_post_status($control->ID) === 'draft' &&
    $GLOBALS['bsre_transport_attempts'] === 0, 'Rollback affected fixture controls or tried a transport.');

echo json_encode([
    'status' => 'MATCHED_ISOLATED_GUIDE_DRAFTS_AND_ROLLBACK',
    'manifest_sha256' => $manifestPin, 'wordpress' => $wp_version, 'php' => PHP_VERSION,
    'stored_drafts' => count($subjects), 'anonymous_query_exclusions' => count($subjects),
    'published_fixture_pages' => count($visible), 'restored_empty_guide_routes' => count($owned),
    'retained_fixture_controls' => count($retained),
    'rendered_links' => array_sum(array_column($subjects, 'rendered_links')),
    'rendered_stage_ctas' => array_sum(array_column($subjects, 'rendered_stage_ctas')),
    'external_transport_attempts' => $GLOBALS['bsre_transport_attempts'],
    'subjects' => $subjects, 'elapsed_seconds' => round(microtime(true) - $started, 3),
], JSON_PRETTY_PRINT | JSON_THROW_ON_ERROR), PHP_EOL;
