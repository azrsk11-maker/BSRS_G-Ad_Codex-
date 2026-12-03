<?php
/** Store, render and undo exact buyer guide drafts inside a fresh SQLite WordPress fixture. */
if (!in_array($argc, [7, 9, 11], true) || PHP_SAPI !== 'cli') {
    throw new RuntimeException('Pass stock core, SQLite driver, private input root, empty scratch, manifest and its SHA-256. See audit handover for optional WXR arguments.');
}
[, $core, $sqlite, $input, $scratch, $manifestFile, $manifestPin] = $argv;
$mode = $argv[7] ?? 'editor';
$bundle = $argv[8] ?? '';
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

function verifyDraftExchange(string $xml, array $guides, string $parentSlug): void {
    verify(!str_contains($xml, '<!DOCTYPE'), 'WXR document types are outside this exchange.');
    $parsed = simplexml_load_string($xml, SimpleXMLElement::class, LIBXML_NONET | LIBXML_NOERROR | LIBXML_NOWARNING);
    verify($parsed instanceof SimpleXMLElement && count($parsed->channel->item) === count($guides) + 1,
        'WXR item count differs from the private manifest.');
    $author = $parsed->channel->children('wp', true)->author;
    verify(count($author) === 1 && (string) $author->author_login === 'isolated-reviews' &&
        (string) $author->author_email === 'reviewer@bsre-guide-review.invalid', 'Unexpected WXR author.');

    $parent = 0;
    $seen = [];
    foreach ($parsed->channel->item as $item) {
        $fields = $item->children('wp', true);
        verify((string) $fields->post_type === 'page' && (string) $fields->status === 'draft' &&
            count($fields->comment) === 0 && count($item->category) === 0, 'WXR contains content other than review drafts.');
        $body = (string) $item->children('content', true)->encoded;
        if ((string) $fields->post_name === $parentSlug) {
            verify($parent === 0 && $body === '' && (int) $fields->post_parent === 0 &&
                count($fields->postmeta) === 0, 'Invalid review hierarchy root.');
            $parent = (int) $fields->post_id;
            continue;
        }
        $brief = (string) $fields->postmeta->meta_value;
        verify($parent > 0 && (int) $fields->post_parent === $parent && count($fields->postmeta) === 1 &&
            (string) $fields->postmeta->meta_key === 'bsre_brief_id' && isset($guides[$brief]) && !isset($seen[$brief]) &&
            (string) $fields->post_name === basename($guides[$brief]['route']) && $body === $guides[$brief]['body'],
            'WXR draft metadata or bytes differ from the exact review input.');
        $seen[$brief] = true;
    }
    verify(count($seen) === count($guides), 'WXR is missing reviewed drafts.');
}

function scopeBody(string $root, string $relative, string $pin, ?string $briefId): string {
    $directory = $briefId === null
        ? '(?!(?i:(?:PROJECT|OFF-PLAN|DEVELOPER)-[0-9]{3})/DRAFT\.)[a-zA-Z0-9-]+/(?:COMMUNITY-[0-9]{3}/)?'
        : '(?:[a-zA-Z0-9-]+/)?' . preg_quote($briefId, '~') . '/';
    verify((bool) preg_match('~^' . $directory . 'DRAFT\.private\.html$~D', $relative), 'Invalid guide body path.');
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
verify($mode === ([7 => 'editor', 9 => 'wxr-export', 11 => 'wxr-import'][$argc]), 'Invalid isolated mode.');
if ($mode === 'wxr-export') {
    verify(!file_exists($bundle), 'Use a new WXR output file.');
} elseif ($mode === 'wxr-import') {
    $reviewExchange = exact($bundle, $argv[9]);
    exact($argv[10], 'd1b4d5c516351a5433fd98a58e1ff965c7822048d63de38840b6c7c506f422a6');
}
$manifest = json_decode(exact($manifestFile, $manifestPin), true, 20, JSON_THROW_ON_ERROR);
$guideScopes = [
    'bsre-isolated-guide-editor-v1' => ['communities', '/^COMMUNITY-[0-9]{3}$/D', 'Community'],
    'bsre-isolated-project-editor-v1' => ['projects', '/^PROJECT-(?!000)[0-9]{3}$/D', 'Project'],
    'bsre-isolated-off-plan-editor-v1' => ['investment', '/^OFF-PLAN-(?!000)[0-9]{3}$/D', 'Off-plan'],
    'bsre-isolated-developer-editor-v1' => ['developers', '/^DEVELOPER-(?!000)[0-9]{3}$/D', 'Developer'],
];
verify(is_array($manifest) && count($manifest) === 2 &&
    is_string($manifest['schema'] ?? null) && isset($guideScopes[$manifest['schema']]) &&
    is_array($manifest['subjects'] ?? null) && count($manifest['subjects']) > 0 &&
    count($manifest['subjects']) <= 300, 'Invalid guide manifest.');

[$parentSlug, $briefPattern, $guideLabel] = $guideScopes[$manifest['schema']];
$isCommunity = $parentSlug === 'communities';
$routePattern = '~^/' . $parentSlug . '/[a-z0-9-]+/$~D';
$stageCtas = ['/enquire/resale/', '/enquire/off-plan/'];
$allowedPublishers = ['nshama.ae', 'nshamacommunity.ae', 'rta.ae'];
$guides = $routes = [];
foreach ($manifest['subjects'] as $id => $row) {
    verify((bool) preg_match($briefPattern, $id) && is_array($row) && count($row) === 4 &&
        is_string($row['route'] ?? null) && preg_match($routePattern, $row['route']) &&
        is_string($row['body_path'] ?? null) && is_string($row['body_sha256'] ?? null) &&
        is_array($row['links'] ?? null) && array_is_list($row['links']) && $row['links'] !== [],
        'Invalid guide subject or route.');
    verify($isCommunity || $row['links'] === ['https://blackswanrealestate.ae/enquire/off-plan/'],
        "$guideLabel drafts must have the exact reviewed off-plan enquiry link.");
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
    $body = scopeBody($input, $row['body_path'], $row['body_sha256'], $isCommunity ? null : $id);
    verify(!preg_match('/<\s*(script|iframe|form|img|style|input|button)\b|\bon\w+=/i', $body),
        'Unexpected active or non-editorial markup.');
    $guides[$id] = $row + ['body' => $body, 'stage_ctas' => count($ctas)];
}
if ($mode === 'wxr-import') {
    verifyDraftExchange($reviewExchange, $guides, $parentSlug);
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

function insertDraft(string $slug, int $parent, string $body, int $author = 0): WP_Post {
    $id = wp_insert_post(wp_slash([
        'post_title' => $slug, 'post_name' => $slug, 'post_type' => 'page',
        'post_status' => 'draft', 'post_parent' => $parent, 'post_content' => $body, 'post_author' => $author,
    ]), true);
    verify(is_int($id) && $id > 0, 'Draft storage failed in the isolated fixture.');
    $stored = get_post($id);
    verify($stored instanceof WP_Post && $stored->post_content === $body && $stored->post_status === 'draft' &&
        $stored->post_parent === $parent && $stored->post_name === $slug, 'Stored draft bytes or identity changed.');
    return $stored;
}

$reviewer = 0;
$archiveHash = null;
if ($mode !== 'editor') {
    $reviewer = wp_insert_user(['user_login' => 'isolated-reviews', 'user_pass' => wp_generate_password(),
        'user_email' => 'reviewer@bsre-guide-review.invalid', 'role' => 'administrator']);
    verify(is_int($reviewer) && $reviewer > 0, 'Unable to create fictional author for draft exchange.');
}

// The target control occupies the source parent ID to exercise native parent remapping.
$parent = $mode === 'wxr-import' ? null : insertDraft($parentSlug, 0, '', $reviewer);
$control = insertDraft('unrelated-fixture-control', 0, '<p>Unrelated fixture draft.</p>');
$controlBytes = $control->post_content;
if ($mode === 'wxr-import') {
    verify($control->ID === 1 && get_page_by_path($parentSlug) === null, 'Import target is not the expected empty hierarchy.');
    $unpack = "$scratch/importer";
    (new PharData($argv[10]))->extractTo($unpack);
    define('WP_LOAD_IMPORTERS', true);
    require "$unpack/wordpress-importer/wordpress-importer.php";
    add_filter('import_allow_create_users', '__return_false');
    add_filter('import_allow_fetch_attachments', '__return_false');
    $_POST['imported_authors'] = ['isolated-reviews'];
    $_POST['user_map'] = [$reviewer];
    wp_set_current_user($reviewer);
    $importer = new WP_Import();
    $importer->fetch_attachments = false;
    ob_start();
    $importer->import($bundle, ['rewrite_urls' => false]);
    ob_end_clean();
    wp_set_current_user(0);
    $parent = get_page_by_path($parentSlug);
    verify($parent instanceof WP_Post && $parent->post_status === 'draft' && $parent->post_parent === 0 &&
        (int) $parent->post_author === $reviewer && $parent->ID !== 1, 'Importer failed to remap the draft parent.');
    verify(count(get_users()) === 1 && get_posts(['post_type' => 'attachment', 'post_status' => 'any']) === [],
        'Import created other authors or attachments.');
    $archiveHash = $argv[9];
}
$subjects = $owned = [];
foreach ($guides as $guideId => $row) {
    $slug = basename($row['route']);
    $existing = get_page_by_path(trim($row['route'], '/'));
    if ($mode === 'wxr-import') {
        verify($existing instanceof WP_Post && $existing->post_status === 'draft' &&
            $existing->post_content === $row['body'] && (int) $existing->post_author === $reviewer &&
            $existing->post_parent === $parent->ID && get_post_meta($existing->ID, 'bsre_brief_id', true) === $guideId,
            'Imported post bytes, status, parent, author or brief ID changed.');
        $post = $existing;
    } else {
        verify($existing === null, 'Local guide route is already occupied.');
        $post = insertDraft($slug, $parent->ID, $row['body'], $reviewer);
        if ($mode === 'wxr-export') {
            verify((bool) add_post_meta($post->ID, 'bsre_brief_id', $guideId, true), 'Could not bind export brief ID.');
        }
    }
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

if ($mode === 'wxr-export') {
    require ABSPATH . 'wp-admin/includes/export.php';
    ob_start();
    export_wp(['content' => 'page', 'status' => 'draft', 'author' => $reviewer]);
    $xml = ob_get_clean();
    verifyDraftExchange($xml, $guides, $parentSlug);
    $output = fopen($bundle, 'xb');
    verify($output !== false && fwrite($output, $xml) === strlen($xml) && fclose($output), 'WXR write failed.');
    $archiveHash = hash('sha256', $xml);
}

foreach ($owned as $draftId => $route) {
    $draft = get_post($draftId);
    verify($draft instanceof WP_Post && $draft->post_status === 'draft' && $draft->post_parent === $parent->ID &&
        '/' . get_page_uri($draftId) . '/' === $route, 'Rollback scope changed before deleting draft.');
    verify(wp_delete_post($draftId, true) instanceof WP_Post && get_post($draftId) === null &&
        get_page_by_path(trim($route, '/')) === null, 'Isolated draft rollback failed.');
}
$retained = get_posts(['post_type' => 'page', 'post_status' => 'any', 'numberposts' => -1, 'fields' => 'ids']);
sort($retained);
$expectedRetained = [$parent->ID, $control->ID];
sort($expectedRetained);
verify($retained === $expectedRetained && get_post($control->ID)->post_content === $controlBytes &&
    get_post_status($parent->ID) === 'draft' && get_post_status($control->ID) === 'draft' &&
    $GLOBALS['bsre_transport_attempts'] === 0, 'Rollback affected fixture controls or tried a transport.');

echo json_encode([
    'status' => 'MATCHED_ISOLATED_GUIDE_DRAFTS_AND_ROLLBACK', 'mode' => $mode, 'wxr_sha256' => $archiveHash,
    'manifest_sha256' => $manifestPin, 'wordpress' => $wp_version, 'php' => PHP_VERSION,
    'stored_drafts' => count($subjects), 'anonymous_query_exclusions' => count($subjects),
    'published_fixture_pages' => count($visible), 'restored_empty_guide_routes' => count($owned),
    'retained_fixture_controls' => count($retained),
    'rendered_links' => array_sum(array_column($subjects, 'rendered_links')),
    'rendered_stage_ctas' => array_sum(array_column($subjects, 'rendered_stage_ctas')),
    'external_transport_attempts' => $GLOBALS['bsre_transport_attempts'],
    'subjects' => $subjects, 'elapsed_seconds' => round(microtime(true) - $started, 3),
], JSON_PRETTY_PRINT | JSON_THROW_ON_ERROR), PHP_EOL;
