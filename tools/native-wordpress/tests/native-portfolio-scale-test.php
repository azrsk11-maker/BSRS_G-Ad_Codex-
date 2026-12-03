<?php
/** Exercise the complete planning portfolio in a fresh, disposable WordPress database. */
declare(strict_types=1);

use BSRE\NativeDraftLab as Writer;

function portfolio_check(bool $condition, string $label): void {
    if (!$condition) throw new RuntimeException('Native portfolio check failed: ' . $label);
}

$started = hrtime(true);
$wordpress = '/opt/wordpress';
$reviewed = '/opt/reviewed';
portfolio_check(PHP_SAPI === 'cli' && function_exists('posix_geteuid') && posix_geteuid() !== 0
    && is_dir('/sys/class/net') && is_readable('/proc/net/route') && is_readable('/proc/self/status'),
    'disposable CLI identity');
$interfaces = array_values(array_diff(scandir('/sys/class/net'), ['.', '..']));
$routes = preg_split('/\r?\n/', trim(file_get_contents('/proc/net/route')));
$processStatus = file_get_contents('/proc/self/status');
portfolio_check($interfaces === ['lo'] && count($routes) === 1
    && preg_match('/^CapEff:\s*0+$/m', $processStatus) === 1
    && preg_match('/^NoNewPrivs:\s*1$/m', $processStatus) === 1
    && !file_exists('/var/run/docker.sock'), 'network-none and unprivileged process');
$manifestPath = $reviewed . '/native-page-manifest.json';
$writerPath = $reviewed . '/native-draft-writer.php';
portfolio_check(!is_writable($wordpress) && !is_writable($reviewed)
    && is_file($wordpress . '/wp-load.php') && is_file($writerPath) && is_file($manifestPath),
    'read-only lab inputs');

$sourceBytes = file_get_contents($manifestPath);
$source = json_decode($sourceBytes, true, 512, JSON_THROW_ON_ERROR);
$plannedPages = $source['pages'] ?? [];
portfolio_check(($source['schema'] ?? '') === 'bsre-native-page-plan-v1' && ($source['mode'] ?? '') === 'PLAN_ONLY'
    && ($source['page_count'] ?? 0) === 360 && array_is_list($plannedPages) && count($plannedPages) === 360
    && ($source['native_policy']['apply_supported'] ?? true) === false
    && ($source['native_policy']['publication_allowed'] ?? true) === false, 'all 360 held planning slots');

define('WP_INSTALLING', true);
require $wordpress . '/wp-load.php';
require_once ABSPATH . 'wp-admin/includes/upgrade.php';
portfolio_check(ABSPATH === $wordpress . '/' && DB_NAME === 'bsre_synthetic'
    && DB_HOST === 'localhost:/tmp/bsre.sock' && $wpdb->prefix === 'synthetic_'
    && WP_HOME === 'http://bsre.invalid' && WP_SITEURL === 'http://bsre.invalid'
    && WP_HTTP_BLOCK_EXTERNAL === true && DISABLE_WP_CRON === true && !is_multisite()
    && $wpdb->get_var('SELECT DATABASE()') === 'bsre_synthetic'
    && (string) $wpdb->get_var('SELECT COUNT(*) FROM information_schema.tables WHERE TABLE_SCHEMA=DATABASE()') === '0',
    'fresh socket-only synthetic database');
add_filter('pre_wp_mail', '__return_true');
$installation = wp_install('SYNTHETIC BSRE PORTFOLIO', 'synthetic_owner', 'owner@example.invalid', false, '',
    'synthetic-local-fixture-only');
portfolio_check(is_array($installation) && !empty($installation['user_id']), 'stock WordPress installation');
wp_installing(false);
wp_set_current_user((int) $installation['user_id']);

require $writerPath;
define('BSRE_NATIVE_DRAFT_WRITER_ENABLED', true);
$nonce = wp_create_nonce('bsre_native_draft_lab');
Writer\initialize($nonce);

$ordinaryId = wp_insert_post(['post_type' => 'page', 'post_status' => 'publish', 'post_name' => 'ordinary-portfolio-control',
    'post_title' => 'Synthetic ordinary page', 'post_content' => '<p>Existing ordinary page.</p>'], true);
$parentId = wp_insert_post(['post_type' => 'page', 'post_status' => 'draft', 'post_name' => 'synthetic-portfolio',
    'post_title' => 'SYNTHETIC LAB portfolio parent', 'meta_input' => ['_bsre_native_lab_parent' => Writer\SCHEMA]], true);
portfolio_check(is_int($ordinaryId) && $ordinaryId > 0 && is_int($parentId) && $parentId > 0,
    'ordinary published control and synthetic draft parent');
$ordinaryBefore = Writer\snapshot($ordinaryId);
$parentBefore = Writer\snapshot($parentId);
portfolio_check($ordinaryBefore['post']['post_status'] === 'publish' && $parentBefore['post']['post_status'] === 'draft',
    'initial native control states');
$parentDigest = Writer\digest($parentBefore);

$full = ['schema' => Writer\SCHEMA, 'mode' => 'SYNTHETIC_LAB_ONLY', 'site_origin' => 'http://bsre.invalid', 'pages' => []];
foreach ($plannedPages as $index => $page) {
    $campaign = sprintf('BSRE-C%04d', $index + 1);
    $landing = sprintf('BSRE-LP%04d', $index + 1);
    $slug = strtolower($campaign);
    portfolio_check($page['campaign_key'] === $campaign && $page['landing_page_id'] === $landing
        && $page['proposed_path'] === '/lp/' . $slug . '/'
        && $page['content_state'] === 'BLOCKED_SOURCE_REQUIRED'
        && array_key_exists('actual_url', $page) && $page['actual_url'] === null
        && array_key_exists('cms_page_id', $page) && $page['cms_page_id'] === null,
        'unchanged planned slot ' . ($index + 1));
    $full['pages'][] = ['campaign_key' => $page['campaign_key'], 'landing_page_id' => $page['landing_page_id'],
        'parent_cms_id' => $parentId, 'parent_state_sha256' => $parentDigest, 'post_name' => $slug,
        'path' => '/synthetic-portfolio/' . $slug . '/'];
}

$last = array_key_last($full['pages']);
$saved = [];
$writeStarted = hrtime(true);
foreach ($full['pages'] as $index => $page) {
    $manifest = $full;
    if ($index !== 0 && $index !== $last) $manifest['pages'] = [$page];
    $campaign = $page['campaign_key'];
    $request = ['operation_key' => 'portfolio-create-' . $page['post_name'], 'action' => 'create',
        'campaign_key' => $campaign, 'expected' => Writer\expectation(null),
        'content' => ['post_title' => 'SYNTHETIC LAB portfolio ' . $campaign,
            'post_content' => '<!-- BSRE SYNTHETIC LAB ONLY --><p>Disposable portfolio fixture.</p>',
            'post_excerpt' => 'Synthetic fixture']];
    $receipt = Writer\apply($manifest, $request, $nonce);
    $id = $receipt['cms_page_id'];
    portfolio_check(is_int($id) && $id > 0 && !isset($saved[$id])
        && $receipt['before'] === Writer\expectation(null), 'unique native creation ' . ($index + 1));
    $saved[$id] = ['page' => $page, 'receipt' => $receipt];
    if ($index === 0) {
        $firstRequest = $request;
        $firstReceipt = $receipt;
    }
}
$writeSeconds = (hrtime(true) - $writeStarted) / 1e9;

portfolio_check(Writer\apply($full, $firstRequest, $nonce) === $firstReceipt, 'exact full-manifest replay after all writes');
wp_cache_flush();
$children = $wpdb->get_results($wpdb->prepare("SELECT ID, post_status FROM {$wpdb->posts}
    WHERE post_type='page' AND post_parent=%d ORDER BY ID", $parentId), ARRAY_A);
portfolio_check(count($children) === 360 && array_map('intval', array_column($children, 'ID')) === array_keys($saved)
    && array_unique(array_column($children, 'post_status')) === ['draft'], 'exactly 360 native children and zero published children');

$revisions = [];
foreach ($saved as $id => $savedPage) {
    ['page' => $page, 'receipt' => $receipt] = $savedPage;
    $state = Writer\snapshot($id);
    $nativePost = get_post($id);
    $uri = trim($page['path'], '/');
    portfolio_check($nativePost instanceof WP_Post && $nativePost->post_type === 'page'
        && $nativePost->post_status === 'draft' && (int) $nativePost->post_parent === $parentId
        && $nativePost->post_name === $page['post_name'] && get_page_uri($id) === $uri
        && (int) (get_page_by_path($uri, OBJECT, 'page')->ID ?? 0) === $id
        && get_post_meta($id, '_bsre_campaign_key', false) === [$page['campaign_key']]
        && get_post_meta($id, '_bsre_landing_page_id', false) === [$page['landing_page_id']]
        && get_post_meta($id, '_bsre_native_writer_owned', false) === [Writer\SCHEMA], 'exact native route and metadata');
    $latest = Writer\latest($state);
    portfolio_check($latest !== null && !isset($revisions[$latest]) && wp_is_post_revision($latest) === $id
        && $receipt['after'] === Writer\expectation($state), 'exact distinct native revision and receipt');
    $revisions[$latest] = true;
}
portfolio_check(Writer\snapshot($ordinaryId) === $ordinaryBefore && Writer\snapshot($parentId) === $parentBefore,
    'ordinary published page and parent preserved');
portfolio_check(file_get_contents($manifestPath) === $sourceBytes, 'planning source bytes preserved');

echo json_encode(['phase' => 'native_portfolio_scale', 'status' => 'PASS', 'scope' => 'DISPOSABLE_SYNTHETIC_LAB_ONLY',
    'planned_slots' => count($plannedPages), 'native_drafts' => count($children), 'unique_cms_ids' => count($saved),
    'verified_revisions' => count($revisions), 'published_children' => 0, 'ordinary_page_preserved' => true,
    'full_allowlist_writes' => 2, 'singleton_allowlist_writes' => count($saved) - 2, 'exact_replays' => 1,
    'source_manifest_sha256' => hash('sha256', $sourceBytes), 'source_manifest_unchanged' => true,
    'write_seconds' => round($writeSeconds, 3), 'elapsed_seconds' => round((hrtime(true) - $started) / 1e9, 3),
    'production_authorized' => false], JSON_UNESCAPED_SLASHES | JSON_THROW_ON_ERROR) . PHP_EOL;

require $reviewed . '/native-portfolio-visibility-test.php';
