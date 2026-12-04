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
        throw new RuntimeException($message);
    }
}

function exact(string $path, string $pin): string {
    $raw = file_get_contents($path);
    verify($raw !== false && hash('sha256', $raw) === $pin, 'Pinned input bytes changed.');
    return $raw;
}

function verifyDraftExchange(string $xml, array $guides, bool $topLevel, string $metaKey): void {
    verify(!str_contains($xml, '<!DOCTYPE'), 'WXR document types are outside this exchange.');
    $parsed = simplexml_load_string($xml, SimpleXMLElement::class, LIBXML_NONET | LIBXML_NOERROR | LIBXML_NOWARNING);
    verify($parsed instanceof SimpleXMLElement && count($parsed->channel->item) === count($guides) + (int) !$topLevel,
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
        if (!$topLevel && (string) $fields->post_name === 'communities') {
            verify($parent === 0 && $body === '' && (int) $fields->post_parent === 0 &&
                count($fields->postmeta) === 0, 'Invalid review hierarchy root.');
            $parent = (int) $fields->post_id;
            continue;
        }
        $brief = (string) $fields->postmeta->meta_value;
        verify(($topLevel || $parent > 0) && (int) $fields->post_parent === $parent && count($fields->postmeta) === 1 &&
            (string) $fields->postmeta->meta_key === $metaKey && isset($guides[$brief]) && !isset($seen[$brief]) &&
            (string) $fields->post_name === basename($guides[$brief]['route']) && $body === $guides[$brief]['body'],
            'WXR draft metadata or bytes differ from the exact review input.');
        if ($topLevel) {
            verify((string) $item->title === $guides[$brief]['title'] &&
                (string) $fields->post_date === $guides[$brief]['date'], 'WXR review title or fixture date changed.');
        }
        $seen[$brief] = true;
    }
    verify(count($seen) === count($guides), 'WXR is missing reviewed drafts.');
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

function readGlobalDrafts(array $manifest, string $directory): array {
    $previewPin = 'dd0ef4325020f0d6e55207c602811fa02bf82aaf93c988457478f571b31c1213';
    $rosterPin = 'd380f3fa208719645d3f81532ba3bb22e1d9f93322d99750c8a0f163247d9bd0';
    $cta = 'https://blackswanrealestate.ae/enquire/off-plan/';
    $link = '<a href="' . $cta . '">';
    verify(count($manifest) === 3 && ($manifest['source_manifest_sha256'] ?? null) === $previewPin &&
        is_array($manifest['drafts'] ?? null) && array_is_list($manifest['drafts']) && count($manifest['drafts']) === 59,
        'Unexpected global preview scope.');
    $drafts = [];
    foreach ($manifest['drafts'] as $index => $row) {
        $locale = $row['locale'] ?? '';
        verify(is_string($locale) && preg_match('/^[a-z]{2,3}(?:-[A-Z][a-z]{3})?-[A-Z]{2}$/D', $locale) &&
            !isset($drafts[$locale]), 'Invalid or repeated global review locale.');
        $slug = 'off-plan-dubai-' . strtolower($locale);
        $date = sprintf('2000-01-02 00:00:%02d', $index + 1);
        $title = $row['editor_title'] ?? '';
        verify(($row['path'] ?? null) === "/$slug/" && ($row['editor_body_file'] ?? null) === "$slug.private.html" &&
            ($row['fixture_date'] ?? null) === $date && is_string($title) && trim($title) !== '' &&
            hash('sha256', $title) === ($row['editor_title_sha256'] ?? null) &&
            is_string($row['editor_body_sha256'] ?? null), 'Unexpected global draft title, route or date.');
        $path = realpath("$directory/$slug.private.html");
        verify($path !== false && str_starts_with($path, $directory . DIRECTORY_SEPARATOR), 'Unsafe global draft path.');
        $body = exact($path, $row['editor_body_sha256']);
        $direction = str_starts_with($locale, 'ar-') ? 'rtl' : 'ltr';
        $root = '<div lang="' . $locale . '" dir="' . $direction . '">';
        $markup = trim($body);
        if (str_starts_with($markup, '<!-- wp:html -->') && str_ends_with($markup, '<!-- /wp:html -->')) {
            $markup = trim(substr($markup, strlen('<!-- wp:html -->'), -strlen('<!-- /wp:html -->')));
        }
        verify(str_starts_with($markup, $root) && str_ends_with($markup, '</div>') &&
            substr_count($markup, $root) === 1 && substr_count($markup, $link) === 1,
            'Global draft language, direction or enquiry link changed.');
        $inner = substr($markup, strlen($root), -strlen('</div>'));
        $textOnly = preg_replace('~</?(?:div|p|h[2-6]|ul|ol|li|details|summary|strong|em|span|dl|dt|dd)>|</a>|' .
            preg_quote($link, '~') . '~', '', $inner);
        verify($textOnly !== null && !str_contains($textOnly, '<'), 'Unexpected active or non-editorial global markup.');
        $drafts[$locale] = ['route' => "/$slug/", 'body' => $body, 'title' => $title, 'date' => $date,
            'body_sha256' => $row['editor_body_sha256'], 'links' => [$cta], 'stage_ctas' => 1];
    }
    verify(hash('sha256', implode("\n", array_keys($drafts))) === $rosterPin, 'Global draft roster changed.');
    return $drafts;
}

function readServiceDrafts(array $manifest, string $directory, bool $hub): array {
    $previewPin = '1ca75ad714a21e5e0e6d9c5fd2f2d9363257e475289456c4681470b04a6df9c9';
    $rosterPin = $hub ? '95dfc0e9d22912436b2b981fb7c7a8c5aab2b33b32a33d48da88d73aca7d2206' :
        '5f2bbb785cbe112f16ea58c120e8518e96e697834c9e435b4b5ce7c45fcfcdd8';
    $services = $hub ? ['hub'] : ['let', 'rent', 'resale', 'sell'];
    verify(count($manifest) === 3 && ($manifest['source_manifest_sha256'] ?? null) === $previewPin &&
        is_array($manifest['drafts'] ?? null) && array_is_list($manifest['drafts']) &&
        count($manifest['drafts']) === ($hub ? 69 : 276),
        'Unexpected held service preview scope.');
    $drafts = [];
    foreach ($manifest['drafts'] as $index => $row) {
        verify(is_array($row) && count($row) === ($hub ? 10 : 9), 'Invalid held service draft record.');
        $service = $row['service'] ?? '';
        $locale = $row['locale'] ?? '';
        verify(in_array($service, $services, true) &&
            is_string($locale) && preg_match('/^[a-z]{2,3}(?:-[A-Z][a-z]{3})?-[A-Z]{2}$/D', $locale),
            'Invalid held service or locale.');
        $subject = "$service:$locale";
        $slug = "property-$service-dubai-" . strtolower($locale);
        $date = gmdate('Y-m-d H:i:s', gmmktime(0, 0, 0, 1, 2, 2000) + $index + 1);
        $title = $row['editor_title'] ?? '';
        verify(($row['subject'] ?? null) === $subject && !isset($drafts[$subject]) &&
            ($row['path'] ?? null) === "/$slug/" && ($row['editor_body_file'] ?? null) === "$slug.private.html" &&
            ($row['fixture_date'] ?? null) === $date && is_string($title) && trim($title) !== '' &&
            hash('sha256', $title) === ($row['editor_title_sha256'] ?? null) &&
            is_string($row['editor_body_sha256'] ?? null), 'Unexpected held service title, subject, route or date.');
        $path = realpath("$directory/$slug.private.html");
        verify($path !== false && is_file($path) && str_starts_with($path, $directory . DIRECTORY_SEPARATOR),
            'Unsafe held service draft path.');
        $body = exact($path, $row['editor_body_sha256']);
        $markup = trim($body);
        $open = '<!-- wp:html -->';
        $close = '<!-- /wp:html -->';
        verify(str_starts_with($markup, $open) && str_ends_with($markup, $close),
            'Held service draft requires one HTML editor block.');
        $markup = trim(substr($markup, strlen($open), -strlen($close)));
        $direction = str_starts_with($locale, 'ar-') ? 'rtl' : 'ltr';
        $root = '<div lang="' . $locale . '" dir="' . $direction . '">';
        verify(str_starts_with($markup, $root) && str_ends_with($markup, '</div>'),
            'Held service draft language or reading direction changed.');
        $inner = substr($markup, strlen($root), -strlen('</div>'));
        $textOnly = preg_replace('~</?(?:div|p|h[1-6]|ul|ol|li|details|summary|strong|em|span|dl|dt|dd)>~', '', $inner);
        verify($textOnly !== null && trim($textOnly) !== '' && !str_contains($textOnly, '<') &&
            ($xml = simplexml_load_string($markup, SimpleXMLElement::class, LIBXML_NONET | LIBXML_NOERROR | LIBXML_NOWARNING)) instanceof SimpleXMLElement,
            'Unexpected active or malformed held service markup.');
        if ($hub) {
            verifyHubNavigation($row['navigation'] ?? null, $locale, $title, $xml);
        }
        $drafts[$subject] = ['route' => "/$slug/", 'body' => $body, 'title' => $title, 'date' => $date,
            'locale' => $locale, 'body_sha256' => $row['editor_body_sha256'], 'links' => [], 'stage_ctas' => 0];
    }
    verify(hash('sha256', implode("\n", array_keys($drafts))) === $rosterPin, 'Held service draft roster changed.');
    return $drafts;
}

function verifyHubNavigation($navigation, string $locale, string $title, SimpleXMLElement $xml): void {
    $children = iterator_to_array($xml->children(), false);
    verify(is_array($navigation) && array_is_list($navigation) && count($navigation) === 5 &&
        count($children) === 3 && trim((string) $xml) === '', 'Expected one held hub heading, intro and navigation list.');
    [$heading, $intro, $list] = $children;
    verify($heading->getName() === 'h2' && count($heading) === 0 && (string) $heading === $title &&
        $intro->getName() === 'p' && count($intro) === 0 && trim((string) $intro) !== '' &&
        $list->getName() === 'ul' && count($list) === 5 && trim((string) $list) === '', 'Unexpected held hub copy.');

    $labels = iterator_to_array($list->children(), false);
    $suffix = strtolower($locale);
    foreach (['off-plan', 'resale', 'rent', 'sell', 'let'] as $index => $role) {
        $slug = $role === 'off-plan' ? 'off-plan' : "property-$role";
        $row = $navigation[$index];
        $label = $labels[$index];
        verify(is_array($row) && count($row) === 2 && ($row['service'] ?? null) === $role &&
            ($row['path'] ?? null) === "/$slug-dubai-$suffix/" &&
            $label->getName() === 'li' && trim((string) $label) === '' && count($label) === 1 &&
            isset($label->span) && count($label->span->children()) === 0 && trim((string) $label->span) !== '',
            'Unexpected held hub navigation path or inert label.');
    }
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
$hubReview = ($manifest['schema'] ?? null) === 'bsre.hub.editor-review-packet.v1';
$service = ($manifest['schema'] ?? null) === 'bsre.service.editor-review-packet.v1';
$localizedHeld = $service || $hubReview;
$global = ($manifest['schema'] ?? null) === 'bsre.offplan.global-editor-review-packet.v1';
$regional = ($manifest['schema'] ?? null) === 'bsre.offplan.native-editor-review-packet.v1';
$topLevel = $localizedHeld || $global || $regional;
$metaKey = $localizedHeld ? 'bsre_review_service_locale' : ($topLevel ? 'bsre_review_locale' : 'bsre_brief_id');
verify($topLevel || (is_array($manifest) && count($manifest) === 2 &&
    ($manifest['schema'] ?? null) === 'bsre-isolated-guide-editor-v1' &&
    is_array($manifest['subjects'] ?? null) && count($manifest['subjects']) > 0 &&
    count($manifest['subjects']) <= 300), 'Invalid draft manifest.');

$stageCtas = ['/enquire/resale/', '/enquire/off-plan/'];
$allowedPublishers = ['nshama.ae', 'nshamacommunity.ae', 'rta.ae'];
$routes = [];
$manifestDir = dirname(realpath($manifestFile));
$guides = match (true) {
    $localizedHeld => readServiceDrafts($manifest, $manifestDir, $hubReview),
    $global => readGlobalDrafts($manifest, $manifestDir),
    $regional => readRegionalDrafts($manifest, $manifestDir),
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
    verifyDraftExchange($reviewExchange, $guides, $topLevel, $metaKey);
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
if ($mode !== 'editor') {
    $reviewer = wp_insert_user(['user_login' => 'isolated-reviews', 'user_pass' => wp_generate_password(),
        'user_email' => 'reviewer@bsre-guide-review.invalid', 'role' => 'administrator']);
    verify(is_int($reviewer) && $reviewer > 0, 'Unable to create fictional author for draft exchange.');
}

// The target control occupies the source parent ID to exercise native parent remapping.
$parent = $topLevel || $mode === 'wxr-import' ? null : insertDraft('communities', 0, '', $reviewer);
$control = insertDraft($topLevel ? 'off-plan-dubai-en-in' : 'unrelated-fixture-control', 0, '<p>Unrelated fixture draft.</p>');
$controls = [$control->ID => $control];
if ($topLevel) {
    $notice = insertDraft('property-enquiry-privacy-notice', 0, '<p>Unrelated notice fixture.</p>');
    $hub = insertDraft('enquire', 0, '<p>Unrelated hub fixture.</p>');
    $uae = insertDraft('off-plan', $hub->ID, '<p>Unrelated UAE fixture.</p>');
    $controls += [$notice->ID => $notice, $hub->ID => $hub, $uae->ID => $uae];
}
if ($localizedHeld) {
    foreach (['resale', 'rent', 'sell', 'let'] as $role) {
        $canonical = insertDraft($role, $hub->ID, '<p>Existing service enquiry fixture.</p>');
        $controls[$canonical->ID] = $canonical;
    }
}
if ($global) {
    foreach (['en-ae', 'ar-ae', 'en-de', 'de-de', 'en-fr', 'fr-fr', 'hi-in', 'en-tw', 'zh-hant-tw'] as $held) {
        $controlLocale = insertDraft('off-plan-dubai-' . $held, 0, '<p>Existing review scope fixture.</p>');
        $controls[$controlLocale->ID] = $controlLocale;
    }
}
if ($mode === 'wxr-import') {
    verify($control->ID === 1 && get_page_by_path('communities') === null, 'Import target is not the expected review fixture.');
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
    if (!$topLevel) {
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
            $existing->post_parent === $parentId && get_post_meta($existing->ID, $metaKey, true) === $guideId,
            'Imported post bytes, status, parent, author or brief ID changed.');
        $post = $existing;
    } else {
        verify($existing === null, 'Local guide route is already occupied.');
        $post = insertDraft($slug, $parentId, $row['body'], $reviewer, $row['title'] ?? null, $row['date'] ?? null);
        if ($mode === 'wxr-export') {
            verify((bool) add_post_meta($post->ID, $metaKey, $guideId, true), 'Could not bind review metadata.');
        }
    }
    if ($topLevel) {
        verify($post->post_title === $row['title'] && $post->post_date === $row['date'] &&
            get_page_template_slug($post) === '', 'Review draft title, fixture date or default template changed.');
    }
    verify('/' . get_page_uri($post->ID) . '/' === $row['route'], 'Native parent and slug changed.');
    setup_postdata($post);
    $markup = apply_filters('the_content', $post->post_content);
    verify(trim($markup) !== '', 'Stored guide rendered empty.');
    if ($global || $localizedHeld) {
        $locale = $row['locale'] ?? $guideId;
        $localeMarkup = new WP_HTML_Tag_Processor($markup);
        verify($localeMarkup->next_tag('DIV') && $localeMarkup->get_attribute('lang') === $locale &&
            $localeMarkup->get_attribute('dir') === (str_starts_with($locale, 'ar-') ? 'rtl' : 'ltr'),
            'Rendered locale or reading direction changed.');
    }
    $html = new WP_HTML_Tag_Processor($markup);
    $links = [];
    while ($html->next_tag('A')) {
        $links[] = $html->get_attribute('href');
    }
    verify($links === $row['links'], 'Rendered guide links differ from exact reviewed hrefs.');
    if ($hubReview) {
        $formMarkup = new WP_HTML_Tag_Processor($markup);
        verify(!$formMarkup->next_tag('FORM'), 'Held hub rendered an enquiry form.');
    }
    $anonymous = new WP_Query(['pagename' => trim($row['route'], '/')]);
    verify(!$anonymous->have_posts() && !is_user_logged_in(), 'Anonymous query exposed a local draft.');
    if ($localizedHeld) {
        $previousQuery = $wp_query;
        $wp_query = $anonymous;
        http_response_code(200);
        $wp->handle_404();
        $wp_query = $previousQuery;
        verify($anonymous->is_404() && http_response_code() === 404, 'Anonymous held service draft did not return a 404.');
        http_response_code(200);
    }
    $owned[$post->ID] = $row['route'];
    $subjects[$guideId] = ['route' => $row['route'], 'body_sha256' => $row['body_sha256'],
        'rendered_links' => count($links), 'rendered_stage_ctas' => $row['stage_ctas']];
    if ($topLevel) {
        $subjects[$guideId]['title_sha256'] = hash('sha256', $post->post_title);
        $subjects[$guideId]['fixture_id'] = $post->ID;
    }
}
wp_reset_postdata();
$visible = get_posts(['post_type' => 'page', 'post_status' => 'publish', 'numberposts' => -1]);
verify($visible === [], 'Unexpected published fixture page.');

if ($mode === 'wxr-export') {
    require ABSPATH . 'wp-admin/includes/export.php';
    ob_start();
    export_wp(['content' => 'page', 'status' => 'draft', 'author' => $reviewer]);
    $xml = ob_get_clean();
    verifyDraftExchange($xml, $guides, $topLevel, $metaKey);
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
$expectedRetained = $parent === null ? array_keys($controls) : [$parentId, ...array_keys($controls)];
sort($expectedRetained);
foreach ($controls as $controlId => $before) {
    verify(get_post($controlId)->to_array() === $before->to_array(), 'Scoped rollback changed a protected draft.');
}
verify(count($owned) === count($guides) && $retained === $expectedRetained &&
    ($parent === null || get_post_status($parentId) === 'draft') &&
    $GLOBALS['bsre_transport_attempts'] === 0, 'Rollback affected fixture controls or tried a transport.');

echo json_encode([
    'status' => match (true) {
        $hubReview => 'MATCHED_ISOLATED_HUB_DRAFTS_AND_ROLLBACK',
        $service => 'MATCHED_ISOLATED_SERVICE_DRAFTS_AND_ROLLBACK',
        $global => 'MATCHED_ISOLATED_GLOBAL_OFFPLAN_DRAFTS_AND_ROLLBACK',
        $regional => 'MATCHED_ISOLATED_OFFPLAN_DRAFTS_AND_ROLLBACK',
        default => 'MATCHED_ISOLATED_GUIDE_DRAFTS_AND_ROLLBACK',
    },
    'mode' => $mode, 'wxr_sha256' => $archiveHash,
    'manifest_sha256' => $manifestPin, 'wordpress' => $wp_version, 'php' => PHP_VERSION,
    'stored_drafts' => count($subjects), 'anonymous_query_exclusions' => count($subjects),
    ...($localizedHeld ? ['anonymous_404_responses' => count($subjects)] : []),
    'published_fixture_pages' => count($visible), 'restored_empty_guide_routes' => count($owned),
    'retained_fixture_controls' => count($retained),
    'rendered_links' => array_sum(array_column($subjects, 'rendered_links')),
    'rendered_stage_ctas' => array_sum(array_column($subjects, 'rendered_stage_ctas')),
    'external_transport_attempts' => $GLOBALS['bsre_transport_attempts'],
    'subjects' => $subjects, 'elapsed_seconds' => round(microtime(true) - $started, 3),
], JSON_PRETTY_PRINT | JSON_THROW_ON_ERROR), PHP_EOL;
