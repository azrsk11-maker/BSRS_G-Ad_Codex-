<?php
/** Store, render, exchange and undo pinned editorial drafts in a fresh SQLite WordPress fixture. */
if (!in_array($argc, [7, 9, 11], true) || PHP_SAPI !== 'cli') {
    throw new RuntimeException('Pass stock core, SQLite driver, private input root, empty scratch, manifest and its SHA-256. See audit handover for optional WXR arguments.');
}
[, $core, $sqlite, $input, $scratch, $manifestFile, $manifestPin] = $argv;
$mode = $argv[7] ?? 'editor';
$bundle = $argv[8] ?? '';
$started = microtime(true);

function verify(bool $condition, string $message): void {
    if (!$condition) {
        if (defined('BSRE_ISOLATED_OFFPLAN_NOTICE_STAGING')) {
            fwrite(STDERR, 'Isolated staging: ' . $message . PHP_EOL);
        }
        throw new RuntimeException($message);
    }
}

function exact(string $path, string $pin): string {
    $raw = file_get_contents($path);
    verify($raw !== false && hash('sha256', $raw) === $pin, 'Pinned input bytes changed.');
    return $raw;
}

function verifyDraftExchange(string $xml, array $guides, bool $regional, bool $noticeStaging = false): void {
    verify(!str_contains($xml, '<!DOCTYPE'), 'WXR document types are outside this exchange.');
    $parsed = simplexml_load_string($xml, SimpleXMLElement::class, LIBXML_NONET | LIBXML_NOERROR | LIBXML_NOWARNING);
    verify($parsed instanceof SimpleXMLElement && count($parsed->channel->item) === count($guides) + (int) !$regional,
        'WXR item count differs from the private manifest.');
    $author = $parsed->channel->children('wp', true)->author;
    verify(count($author) === 1 && (string) $author->author_login === 'isolated-reviews' &&
        (string) $author->author_email === 'reviewer@bsre-guide-review.invalid', 'Unexpected WXR author.');

    $parent = 0;
    $seen = [];
    $seenSourceIds = [];
    foreach ($parsed->channel->item as $item) {
        $fields = $item->children('wp', true);
        verify((string) $fields->post_type === 'page' && (string) $fields->status === 'draft' &&
            count($fields->comment) === 0 && count($item->category) === 0, 'WXR contains content other than review drafts.');
        $body = (string) $item->children('content', true)->encoded;
        if (!$regional && (string) $fields->post_name === 'communities') {
            verify($parent === 0 && $body === '' && (int) $fields->post_parent === 0 &&
                count($fields->postmeta) === 0, 'Invalid review hierarchy root.');
            $parent = (int) $fields->post_id;
            continue;
        }
        $brief = (string) $fields->postmeta->meta_value;
        verify(($regional || $parent > 0) && (int) $fields->post_parent === $parent && count($fields->postmeta) === 1 &&
            (string) $fields->postmeta->meta_key === reviewMetaKey($regional) && isset($guides[$brief]) && !isset($seen[$brief]) &&
            (string) $fields->post_name === basename($guides[$brief]['route']) && $body === $guides[$brief]['body'],
            'WXR draft metadata or bytes differ from the exact review input.');
        if ($regional) {
            verify((string) $item->title === $guides[$brief]['title'] &&
                (string) $fields->post_date === $guides[$brief]['date'], 'WXR regional title or fixture date changed.');
        }
        if ($noticeStaging) {
            $sourceId = (string) $fields->post_id;
            verify((string) $fields->post_parent === '0' && count($fields->post_id) === 1 &&
                $sourceId === (string) $guides[$brief]['source_fixture_id'] && !isset($seenSourceIds[$sourceId]),
                'WXR staging source identity or root changed.');
            $seenSourceIds[$sourceId] = true;
        }
        $seen[$brief] = true;
    }
    verify(count($seen) === count($guides), 'WXR is missing reviewed drafts.');
}

function reviewMetaKey(bool $regional): string {
    return $regional ? 'bsre_review_locale' : 'bsre_brief_id';
}

function readRegionalDrafts(array $manifest, string $directory): array {
    $locales = ['de-DE', 'en-DE', 'en-FR', 'fr-FR', 'en-TW', 'zh-Hant-TW'];
    verify(($manifest['draft_creation_authorized'] ?? null) === false &&
        ($manifest['publication_authorized'] ?? null) === false &&
        ($manifest['ads_or_tracking_change_authorized'] ?? null) === false &&
        is_array($manifest['drafts'] ?? null) && count($manifest['drafts']) === count($locales), 'Unexpected regional source scope.');
    $drafts = [];
    foreach ($manifest['drafts'] as $row) {
        $locale = $row['locale'] ?? '';
        verify(in_array($locale, $locales, true) && !isset($drafts[$locale]), 'Invalid or repeated review locale.');
        $slug = 'off-plan-dubai-' . strtolower($locale);
        $title = $row['editor_title'] ?? '';
        verify(($row['path'] ?? null) === "/$slug/" && ($row['slug'] ?? null) === $slug &&
            ($row['post_type'] ?? null) === 'page' && ($row['post_status'] ?? null) === 'draft' &&
            ($row['post_parent'] ?? null) === 0 && ($row['page_template'] ?? null) === 'default' &&
            array_key_exists('cms_page_id', $row) && $row['cms_page_id'] === null &&
            ($row['editor_body_file'] ?? null) === "$slug.private.html" && $title !== '' &&
            hash('sha256', $title) === ($row['editor_title_sha256'] ?? null), 'Unexpected regional title or page identity.');
        $bodyPath = realpath("$directory/$slug.private.html");
        verify($bodyPath !== false && str_starts_with($bodyPath, $directory . DIRECTORY_SEPARATOR), 'Unsafe draft body path.');
        $body = exact($bodyPath, $row['editor_body_sha256']);
        verify(strlen($body) === ($row['editor_body_bytes'] ?? null) &&
            !preg_match('/<\s*(script|iframe|form|img|style|input|button)\b|\bon\w+=/i', $body), 'Unexpected regional markup.');
        // Core import deduplicates on title and date. Use distinct fictional draft timestamps.
        $date = sprintf('2000-01-01 00:00:%02d', array_search($locale, $locales, true) + 1);
        $drafts[$locale] = ['route' => "/$slug/", 'body' => $body, 'title' => $title, 'date' => $date,
            'body_sha256' => $row['editor_body_sha256'], 'links' => ['https://blackswanrealestate.ae/enquire/off-plan/'],
            'stage_ctas' => 1];
    }
    return $drafts;
}

function readOffplanNoticeStaging(array $manifest, string $directory): array {
    $englishNotice = '/property-enquiry-privacy-notice/';
    $landings = [
        'de-DE' => ['/property-enquiry-privacy-notice-de-de/', '72b24c760823407ba8587028b8d52f7951265a7ba813e10881c371e68901f0ef',
            '9a6e2896f7f620a7c896b790bdd2c01a9f68b6975e3e81423db7b382220d558f'],
        'en-DE' => [$englishNotice, 'f8fe00d2a976977f2820bc6ec4edce33dd2db0e086abb98a8be097bb52bf3983',
            '2a674b833702bd78e6b98f45c86ed23bd2bdce0d6127eceed5b423a920665b41'],
        'en-FR' => [$englishNotice, '81cebea7421b72ec816b60cf26d2a5bc5ea5fa27eadacb6039d23c12d0f701be',
            '2a674b833702bd78e6b98f45c86ed23bd2bdce0d6127eceed5b423a920665b41'],
        'fr-FR' => ['/property-enquiry-privacy-notice-fr-fr/', '10fed514e65d0b1bab401ad69d512fb19b44018b55ea6de604c97a22d6483465',
            '7791faffa6c25fbdbf19054d90475b3b9e70411838b7d3c720c0d7f2f5a795c2'],
        'en-TW' => [$englishNotice, '4e38467124ff746292b0dfd6af3f9d11ea4ae08534aa6e5fdc867443ac10c5ec',
            '2a674b833702bd78e6b98f45c86ed23bd2bdce0d6127eceed5b423a920665b41'],
        'zh-Hant-TW' => ['/property-enquiry-privacy-notice-zh-hant-tw/', 'c76e4cd9636ffdf964ea68c0d0b60bfb9207c331595e87c5459f79a7212983c0',
            '12dd8bd85cceed79878f8479a4564f15e817bd292eda9c9c333d01678369f09d'],
    ];
    $noticePins = [
        'de-DE' => 'e4d86d313ab44e089e188b36d1f8238eed41a0d67579ada60eb5f6fa4dc75c71',
        'fr-FR' => '214d352e7c9ff1333656a7944152e35984f093aea70da616d708d8f05744428a',
        'zh-Hant-TW' => '4acd571bef3605996b468f6d90faaeb15f4c5dc959c8a8dc0f3311c2918cc3c6',
    ];
    $controls = [
        ['existing_uae_landing', '/enquire/off-plan/', 'en-AE', 'publish', 26751, null, null],
        ['existing_india_landing', '/off-plan-dubai-en-in/', 'en-IN', 'draft', 26865,
            'a175a7b0200e978b164b2dd6ed380db82219d420cc34b3121b1cf58c8a4bac68', null],
        ['existing_english_notice', $englishNotice, 'en', 'publish', null, null,
            '14d16e50da914f2dcbaceddfa4ab93ae2bdc7a0cb38bede40f76213920352b90'],
    ];
    $controlFields = ['control_id', 'path', 'locale', 'observed_post_status', 'observed_cms_page_id',
        'editor_body_sha256', 'editor_fragment_sha256'];
    verify(is_array($manifest['existing_controls'] ?? null) && count($manifest['existing_controls']) === count($controls),
        'Unexpected existing off-plan comparison controls.');
    foreach ($controls as $index => $values) {
        $actual = $manifest['existing_controls'][$index] ?? null;
        $expected = array_combine($controlFields, $values) + ['included_in_drafts' => false];
        verify(is_array($actual) && count($actual) === count($expected), 'Unexpected existing off-plan comparison controls.');
        foreach ($expected as $field => $value) {
            verify(array_key_exists($field, $actual) && $actual[$field] === $value,
                'Unexpected existing off-plan comparison controls.');
        }
    }
    verify(is_array($manifest['drafts'] ?? null) && array_is_list($manifest['drafts']) && count($manifest['drafts']) === 9 &&
        !array_key_exists('subjects', $manifest), 'Unexpected off-plan staging scope.');
    $byId = [];
    foreach ($manifest['drafts'] as $row) {
        $id = $row['proposal_id'] ?? null;
        verify(is_array($row) && is_string($id) && !isset($byId[$id]) && ($row['editor_copy_approved'] ?? null) === false,
            'Invalid or repeated off-plan staging proposal.');
        $byId[$id] = $row;
    }
    $landingRows = [];
    foreach ($landings as $locale => [$noticePath, $bodyPin, $titlePin]) {
        $row = $byId['landing:' . $locale] ?? null;
        verify($row !== null && ($row['kind'] ?? null) === 'landing' && ($row['locale'] ?? null) === $locale &&
            ($row['notice_path'] ?? null) === $noticePath && ($row['editor_body_sha256'] ?? null) === $bodyPin &&
            ($row['editor_title_sha256'] ?? null) === $titlePin &&
            ($row['editor_title_source'] ?? null) === 'pinned_regional_editor_manifest',
            'Off-plan staging landing source or privacy notice pairing changed.');
        $landingRows[] = $row;
    }
    $drafts = [];
    foreach (readRegionalDrafts(array_replace($manifest, ['drafts' => $landingRows]), $directory) as $locale => $draft) {
        $id = 'landing:' . $locale;
        verify(($byId[$id]['fixture_post_date'] ?? null) === $draft['date'], 'Off-plan staging fixture date changed.');
        $drafts[$id] = $draft + ['kind' => 'landing', 'locale' => $locale, 'notice_path' => $landings[$locale][0],
            'source_fixture_id' => count($drafts) + 5];
    }
    foreach ($noticePins as $locale => $pin) {
        $id = 'notice:' . $locale;
        $row = $byId[$id] ?? null;
        $route = $landings[$locale][0];
        $slug = trim($route, '/');
        $date = sprintf('2000-01-01 00:00:%02d', count($drafts) + 1);
        $title = $row['editor_title'] ?? null;
        verify($row !== null && ($row['locale'] ?? null) === $locale && ($row['kind'] ?? null) === 'notice' &&
            ($row['path'] ?? null) === $route && ($row['slug'] ?? null) === $slug &&
            ($row['post_type'] ?? null) === 'page' && ($row['post_status'] ?? null) === 'draft' &&
            ($row['post_parent'] ?? null) === 0 && ($row['page_template'] ?? null) === 'default' &&
            array_key_exists('cms_page_id', $row) && $row['cms_page_id'] === null && !array_key_exists('notice_path', $row) &&
            ($row['fixture_post_date'] ?? null) === $date && ($row['editor_body_file'] ?? null) === "$slug.private.html" &&
            ($row['editor_body_sha256'] ?? null) === $pin && is_string($title) &&
            ($row['editor_title_source'] ?? null) === 'localized_notice_article_h1_review_only' &&
            hash('sha256', $title) === ($row['editor_title_sha256'] ?? null), 'Unexpected localized notice draft source or identity.');
        $bodyPath = realpath("$directory/$slug.private.html");
        verify($bodyPath !== false && str_starts_with($bodyPath, $directory . DIRECTORY_SEPARATOR), 'Unsafe draft body path.');
        $body = exact($bodyPath, $pin);
        verify(strlen($body) === ($row['editor_body_bytes'] ?? null) &&
            preg_match('~<h1 id="bsre-enquiry-privacy-title">([^<]+)</h1>~u', $body, $heading) === 1 &&
            html_entity_decode(trim($heading[1]), ENT_QUOTES | ENT_HTML5, 'UTF-8') === $title,
            'Localized notice title or fragment changed.');
        preg_match_all('/href="([^"]+)"/', $body, $anchors);
        $drafts[$id] = ['route' => $route, 'body' => $body, 'title' => $title, 'date' => $date, 'body_sha256' => $pin,
            'links' => $anchors[1], 'stage_ctas' => 0, 'kind' => 'notice', 'locale' => $locale,
            'source_fixture_id' => count($drafts) + 5];
    }
    return $drafts;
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
verify($mode === ([7 => 'editor', 9 => 'wxr-export', 11 => 'wxr-import'][$argc]), 'Invalid isolated mode.');
if ($mode === 'wxr-export') {
    verify(!file_exists($bundle), 'Use a new WXR output file.');
} elseif ($mode === 'wxr-import') {
    $reviewExchange = exact($bundle, $argv[9]);
    exact($argv[10], 'd1b4d5c516351a5433fd98a58e1ff965c7822048d63de38840b6c7c506f422a6');
}
$manifest = json_decode(exact($manifestFile, $manifestPin), true, 20, JSON_THROW_ON_ERROR);
$schema = $manifest['schema'] ?? null;
$noticeStaging = $schema === 'bsre.offplan.notice-staging.v1';
$regional = $noticeStaging || $schema === 'bsre.offplan.native-editor-review-packet.v1';
verify($regional || (is_array($manifest) && count($manifest) === 2 &&
    ($manifest['schema'] ?? null) === 'bsre-isolated-guide-editor-v1' &&
    is_array($manifest['subjects'] ?? null) && count($manifest['subjects']) > 0 &&
    count($manifest['subjects']) <= 300), 'Invalid draft manifest.');

$stageCtas = ['/enquire/resale/', '/enquire/off-plan/'];
$allowedPublishers = ['nshama.ae', 'nshamacommunity.ae', 'rta.ae'];
$routes = [];
$directory = dirname(realpath($manifestFile));
$guides = match (true) {
    $noticeStaging => readOffplanNoticeStaging($manifest, $directory),
    $regional => readRegionalDrafts($manifest, $directory),
    default => [],
};
foreach ($manifest['subjects'] ?? [] as $id => $row) {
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
if ($mode === 'wxr-import') {
    verifyDraftExchange($reviewExchange, $guides, $regional, $noticeStaging);
}

if ($noticeStaging) define('BSRE_ISOLATED_OFFPLAN_NOTICE_STAGING', true);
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
if ($noticeStaging) populate_roles();
wp_installing(false);
verify($wp_version === '7.1.5' && file_exists(DB_PATH) && !is_multisite() && !is_user_logged_in(),
    'Unexpected local WordPress fixture.');
update_option('blogname', 'Isolated buyer guide review');
update_option('blog_public', '0');

function insertDraft(string $slug, int $parent, string $body, int $author = 0, ?string $title = null, ?string $date = null): WP_Post {
    $fields = [
        'post_title' => $title ?? $slug, 'post_name' => $slug, 'post_type' => 'page',
        'post_status' => 'draft', 'post_parent' => $parent, 'post_content' => $body, 'post_author' => $author,
    ];
    if ($date !== null) {
        $fields['post_date'] = $date;
    }
    $id = wp_insert_post(wp_slash($fields), true);
    verify(is_int($id) && $id > 0, 'Draft storage failed in the isolated fixture.');
    $stored = get_post($id);
    verify($stored instanceof WP_Post && $stored->post_title === $fields['post_title'] &&
        $stored->post_content === $body && $stored->post_status === 'draft' &&
        $stored->post_parent === $parent && $stored->post_name === $slug, 'Stored draft bytes or identity changed.');
    return $stored;
}

$reviewer = 0;
$archiveHash = null;
if ($mode !== 'editor' || $noticeStaging) {
    $reviewer = wp_insert_user(['user_login' => 'isolated-reviews', 'user_pass' => wp_generate_password(),
        'user_email' => 'reviewer@bsre-guide-review.invalid', 'role' => 'administrator']);
    verify(is_int($reviewer) && $reviewer > 0, 'Unable to create fictional author for draft exchange.');
}

// The target control occupies the source parent ID to exercise native parent remapping.
$parent = $regional || $mode === 'wxr-import' ? null : insertDraft('communities', 0, '', $reviewer);
$control = insertDraft($regional ? 'off-plan-dubai-en-in' : 'unrelated-fixture-control', 0, '<p>Unrelated fixture draft.</p>');
$controls = [$control->ID => $control];
$remapControls = [];
if ($regional) {
    $notice = insertDraft('property-enquiry-privacy-notice', 0, '<p>Unrelated notice fixture.</p>');
    $hub = insertDraft('enquire', 0, '<p>Unrelated hub fixture.</p>');
    $uae = insertDraft('off-plan', $hub->ID, '<p>Unrelated UAE fixture.</p>');
    $controls += [$notice->ID => $notice, $hub->ID => $hub, $uae->ID => $uae];
}
if ($mode === 'wxr-import') {
    verify($control->ID === 1 && get_page_by_path('communities') === null, 'Import target is not the expected review fixture.');
    if ($noticeStaging) {
        foreach ($guides as $row) {
            $expectedSourceId = $row['source_fixture_id'];
            $reserved = insertDraft('unrelated-import-id-' . $expectedSourceId, 0, '<p>Importer ID collision control.</p>');
            verify($reserved->ID === $expectedSourceId, 'The source fixture ID was not occupied before import.');
            $remapControls[$reserved->ID] = $reserved;
        }
        if (getenv('BSRE_OFFPLAN_STAGING_FIXTURE_COLLISION') === '1') {
            insertDraft('property-enquiry-privacy-notice-de-de', 0, '<p>Occupied isolated review route.</p>');
        }
    }
    foreach ($guides as $row) {
        verify(get_page_by_path(trim($row['route'], '/'), OBJECT, ['page', 'attachment']) === null,
            'A proposed review route is already occupied.');
    }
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
    if (!$regional) {
        $parent = get_page_by_path('communities');
        verify($parent instanceof WP_Post && $parent->post_status === 'draft' && $parent->post_parent === 0 &&
            (int) $parent->post_author === $reviewer && $parent->ID !== 1, 'Importer failed to remap the draft parent.');
    }
    verify(count(get_users()) === 1 && get_posts(['post_type' => 'attachment', 'post_status' => 'any']) === [] &&
        get_option('active_plugins') === [], 'Import created other authors, attachments or active plugins.');
    $archiveHash = $argv[9];
}
$parentId = $parent?->ID ?? 0;
$subjects = $owned = [];
foreach ($guides as $guideId => $row) {
    $slug = basename($row['route']);
    $existing = get_page_by_path(trim($row['route'], '/'));
    if ($mode === 'wxr-import') {
        verify($existing instanceof WP_Post && $existing->post_status === 'draft' &&
            $existing->post_content === $row['body'] && (int) $existing->post_author === $reviewer &&
            $existing->post_parent === $parentId && get_post_meta($existing->ID, reviewMetaKey($regional), true) === $guideId,
            'Imported post bytes, status, parent, author or brief ID changed.');
        $post = $existing;
    } else {
        verify($existing === null, 'Local guide route is already occupied.');
        $reviewerContext = $noticeStaging && $row['kind'] === 'notice';
        if ($reviewerContext) wp_set_current_user($reviewer);
        try {
            $post = insertDraft($slug, $parentId, $row['body'], $reviewer, $row['title'] ?? null, $row['date'] ?? null);
        } finally {
            if ($reviewerContext) wp_set_current_user(0);
        }
        if ($mode === 'wxr-export') {
            verify((bool) add_post_meta($post->ID, reviewMetaKey($regional), $guideId, true), 'Could not bind review metadata.');
        }
    }
    if ($regional) {
        verify($post->post_title === $row['title'] && $post->post_date === $row['date'] &&
            get_page_template_slug($post) === '', 'Regional draft title, fixture date or default template changed.');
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
    if ($regional) {
        $subjects[$guideId]['title_sha256'] = hash('sha256', $post->post_title);
        $subjects[$guideId]['fixture_id'] = $post->ID;
    }
    if ($noticeStaging) {
        $sourceId = $row['source_fixture_id'];
        verify($mode === 'wxr-import' ? $post->ID !== $sourceId : $post->ID === $sourceId,
            'Native staging exchange did not preserve its exact fixture identity boundary.');
        $subjects[$guideId] += ['kind' => $row['kind'], 'locale' => $row['locale'], 'source_fixture_id' => $sourceId];
    }
}
wp_reset_postdata();
$noticeBindings = [];
if ($noticeStaging) {
    foreach ($guides as $id => $row) {
        if ($row['kind'] !== 'landing') continue;
        $localized = !str_starts_with($row['locale'], 'en-');
        $noticeId = $localized ? $subjects['notice:' . $row['locale']]['fixture_id'] : $notice->ID;
        $pairedNotice = get_post($noticeId);
        verify($pairedNotice instanceof WP_Post && $pairedNotice->post_status === 'draft' &&
            '/' . get_page_uri($pairedNotice->ID) . '/' === $row['notice_path'], 'Native staging notice pairing changed.');
        $noticeBindings[$id] = ['landing_path' => $row['route'], 'landing_fixture_id' => $subjects[$id]['fixture_id'],
            'notice_path' => $row['notice_path'], 'notice_fixture_id' => $noticeId,
            'notice_kind' => $localized ? 'localized_draft' : 'existing_english_control'];
    }
}
$visible = get_posts(['post_type' => 'page', 'post_status' => 'publish', 'numberposts' => -1]);
verify($visible === [], 'Unexpected published fixture page.');

if ($mode === 'wxr-export') {
    require ABSPATH . 'wp-admin/includes/export.php';
    ob_start();
    export_wp(['content' => 'page', 'status' => 'draft', 'author' => $reviewer]);
    $xml = ob_get_clean();
    verifyDraftExchange($xml, $guides, $regional, $noticeStaging);
    $output = fopen($bundle, 'xb');
    verify($output !== false && fwrite($output, $xml) === strlen($xml) && fclose($output), 'WXR write failed.');
    $archiveHash = hash('sha256', $xml);
}

foreach ($owned as $draftId => $route) {
    $draft = get_post($draftId);
    verify($draft instanceof WP_Post && $draft->post_status === 'draft' && $draft->post_parent === $parentId &&
        '/' . get_page_uri($draftId) . '/' === $route, 'Rollback scope changed before deleting draft.');
    verify(wp_delete_post($draftId, true) instanceof WP_Post && get_post($draftId) === null &&
        get_page_by_path(trim($route, '/')) === null, 'Isolated draft rollback failed.');
}
$retained = get_posts(['post_type' => 'page', 'post_status' => 'any', 'numberposts' => -1, 'fields' => 'ids']);
sort($retained);
$retainedControls = $controls + $remapControls;
$expectedRetained = $parent === null ? array_keys($retainedControls) : [$parentId, ...array_keys($retainedControls)];
sort($expectedRetained);
foreach ($retainedControls as $controlId => $before) {
    verify(get_post($controlId)->to_array() === $before->to_array(), 'Scoped rollback changed a protected draft.');
}
verify(count($owned) === count($guides) && $retained === $expectedRetained &&
    ($parent === null || get_post_status($parentId) === 'draft') &&
    $GLOBALS['bsre_transport_attempts'] === 0, 'Rollback affected fixture controls or tried a transport.');

echo json_encode([
    'status' => match (true) {
        $noticeStaging => 'MATCHED_ISOLATED_OFFPLAN_LANDINGS_AND_NOTICES_AND_ROLLBACK',
        $regional => 'MATCHED_ISOLATED_OFFPLAN_DRAFTS_AND_ROLLBACK',
        default => 'MATCHED_ISOLATED_GUIDE_DRAFTS_AND_ROLLBACK',
    },
    'mode' => $mode, 'wxr_sha256' => $archiveHash,
    'manifest_sha256' => $manifestPin, 'wordpress' => $wp_version, 'php' => PHP_VERSION,
    'stored_drafts' => count($subjects), 'anonymous_query_exclusions' => count($subjects),
    'published_fixture_pages' => count($visible), 'restored_empty_guide_routes' => count($owned),
    'retained_fixture_controls' => count($retained) - count($remapControls),
    'rendered_links' => array_sum(array_column($subjects, 'rendered_links')),
    'rendered_stage_ctas' => array_sum(array_column($subjects, 'rendered_stage_ctas')),
    'external_transport_attempts' => $GLOBALS['bsre_transport_attempts'],
    'subjects' => $subjects, 'elapsed_seconds' => round(microtime(true) - $started, 3),
] + ($noticeStaging ? ['notice_bindings' => $noticeBindings,
    'retained_import_id_collision_controls' => count($remapControls)] : []), JSON_PRETTY_PRINT | JSON_THROW_ON_ERROR), PHP_EOL;
