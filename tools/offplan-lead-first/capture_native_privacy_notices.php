<?php
/** WP-CLI-only capture of approved, currently bound localized notice blocks. */

namespace BSRE\OffplanPrivacyCapture;

const ORIGIN = 'https://blackswanrealestate.ae';
const APPROVAL_SCHEMA = 'bsre.offplan.approved-privacy-review.v2';
const CAPTURE_SCHEMA = 'bsre.offplan.native-localized-privacy-capture.v1';
const FORWARD_SHA256 = '8d79dc4e8c3a2b831d40ce46690ce2e2339bc1803068d046402153ea203abbea';
const MAX_APPROVAL_BYTES = 65536;
const MAX_CONTENT_BYTES = 65536;
const MAX_OUTPUT_BYTES = 220000;
const PROTECTED_IDS = [26750, 26751, 26761, 26865];
const NOTICE_ROUTES = [
    '/off-plan-dubai-de-de/' => ['de-DE', 'property-enquiry-privacy-notice-de-de', 'ADS_ONLY',
        'e4d86d313ab44e089e188b36d1f8238eed41a0d67579ada60eb5f6fa4dc75c71'],
    '/off-plan-dubai-fr-fr/' => ['fr-FR', 'property-enquiry-privacy-notice-fr-fr', 'INTAKE_ONLY',
        '214d352e7c9ff1333656a7944152e35984f093aea70da616d708d8f05744428a'],
    '/off-plan-dubai-zh-hant-tw/' => ['zh-Hant-TW', 'property-enquiry-privacy-notice-zh-hant-tw', 'INTAKE_ONLY',
        '4acd571bef3605996b468f6d90faaeb15f4c5dc959c8a8dc0f3311c2918cc3c6'],
];

function require_capture($condition, string $message): void {
    if (!$condition) {
        throw new \RuntimeException($message);
    }
}

function exact_keys($record, array $keys): bool {
    return is_array($record) && count($record) === count($keys)
        && !array_diff_key(array_fill_keys($keys, true), $record);
}

function digest($value): bool {
    return is_string($value) && preg_match('/^[0-9a-f]{64}$/D', $value) === 1;
}

function read_approval_file(array $arguments): string {
    $argument = $arguments[0] ?? null;
    require_capture(count($arguments) === 1 && is_string($argument), 'An exact approval file is required.');
    $path = realpath($argument);
    require_capture($path !== false && is_file($path) && is_readable($path), 'Could not open the private approval file.');
    $body = @file_get_contents($path, false, null, 0, MAX_APPROVAL_BYTES + 1);
    require_capture(is_string($body) && strlen($body) <= MAX_APPROVAL_BYTES, 'Approval exceeds the capture bound.');
    return $body;
}

function approved_selection(string $raw, $registered_ids, int $english_id): array {
    require_capture(strlen($raw) > 0 && strlen($raw) <= MAX_APPROVAL_BYTES, 'Approval exceeds the capture bound.');
    $approval = json_decode($raw, true, 16, JSON_THROW_ON_ERROR);
    require_capture(exact_keys($approval, ['schema', 'site_origin', 'scope_sha256', 'forward_archive_sha256', 'routes'])
        && $approval['schema'] === APPROVAL_SCHEMA && $approval['site_origin'] === ORIGIN
        && $approval['forward_archive_sha256'] === FORWARD_SHA256 && digest($approval['scope_sha256'])
        && is_array($approval['routes']) && is_array($registered_ids),
        'Expected the exact .35 private privacy approval and native notice registration.');

    $occupied = array_fill_keys(array_merge(PROTECTED_IDS, [$english_id]), true);
    foreach ($approval['routes'] as $path => $row) {
        require_capture(is_string($path) && is_array($row) && is_int($row['page_id'] ?? null) && $row['page_id'] > 0,
            'Expected exact approved form page identities.');
        $occupied[$row['page_id']] = true;
    }

    $selection = [];
    foreach ($approval['routes'] as $path => $row) {
        if (!isset(NOTICE_ROUTES[$path])) {
            require_capture(!array_key_exists('notice_page_id', $row), 'Unsupported localized notice route.');
            continue;
        }
        [$locale, $slug, $variant, $pin] = NOTICE_ROUTES[$path];
        $url = ORIGIN . '/' . $slug . '/';
        $id = $row['notice_page_id'] ?? null;
        require_capture(exact_keys($row, ['page_id', 'locale', 'privacy_url', 'notice_page_id',
                'notice_block_sha256', 'notice_variant'])
            && is_int($id) && $id > 0 && !isset($occupied[$id])
            && $row['locale'] === $locale && $row['privacy_url'] === $url
            && $row['notice_block_sha256'] === $pin && $row['notice_variant'] === $variant,
            'The approved localized notice scope differs from the pinned review.');
        require_capture(($registered_ids[$path] ?? null) === $id && count(array_keys($registered_ids, $id, true)) === 1,
            'The approved notice ID does not match unique native registration.');
        $occupied[$id] = true;
        $selection[$url] = ['page_id' => $id, 'slug' => $slug, 'sha256' => $pin];
    }
    require_capture($selection !== [], 'No approved localized notice was selected for capture.');
    ksort($selection, SORT_STRING);
    return [$approval['scope_sha256'], $selection];
}

function read_rows($db, string $query): array {
    $rows = $db->get_results($query, ARRAY_A);
    require_capture(is_array($rows) && $db->last_error === '', 'Native notice query did not complete.');
    return $rows;
}

function read_notice($db, string $url, array $rule): array {
    $rows = read_rows($db, $db->prepare(
        "SELECT ID, post_type, post_status, post_parent, post_name, post_content
        FROM {$db->posts} WHERE ID=%d AND BINARY post_type='page' AND BINARY post_status='publish'
        AND post_parent=0 AND OCTET_LENGTH(post_password)=0 AND BINARY post_name=%s
        AND OCTET_LENGTH(post_content) BETWEEN 1 AND %d AND SHA2(CAST(post_content AS BINARY), 256)=%s LIMIT 2",
        $rule['page_id'], $rule['slug'], MAX_CONTENT_BYTES, $rule['sha256']
    ));
    $row = $rows[0] ?? [];
    $body = $row['post_content'] ?? null;
    require_capture(count($rows) === 1 && (string) ($row['ID'] ?? '') === (string) $rule['page_id']
        && ($row['post_type'] ?? '') === 'page' && ($row['post_status'] ?? '') === 'publish'
        && (string) ($row['post_parent'] ?? '') === '0' && ($row['post_name'] ?? '') === $rule['slug']
        && is_string($body) && strlen($body) <= MAX_CONTENT_BYTES
        && hash_equals($rule['sha256'], hash('sha256', $body)),
        'Published native notice identity or pinned editor bytes did not match.');
    $templates = read_rows($db, $db->prepare(
        "SELECT CASE WHEN OCTET_LENGTH(meta_value)=0 OR BINARY meta_value='default' THEN 1 ELSE 0 END AS is_default
        FROM {$db->postmeta} WHERE post_id=%d AND BINARY meta_key='_wp_page_template' LIMIT 2",
        $rule['page_id']
    ));
    require_capture($templates === [] || (count($templates) === 1 && (string) ($templates[0]['is_default'] ?? '') === '1'),
        'Expected one default page template or no explicit template.');

    $page = new \WP_Post((object) [
        'ID' => $rule['page_id'], 'post_type' => 'page', 'post_status' => 'publish',
        'post_parent' => 0, 'post_password' => '', 'post_name' => $rule['slug'],
    ]);
    $uri = get_page_uri($page);
    $permalink = get_permalink($page);
    require_capture($uri === $rule['slug'] && $permalink === $url, 'Native notice URI or permalink differs.');
    return [
        'page_id' => $rule['page_id'], 'post_type' => 'page', 'post_status' => 'publish', 'post_parent' => 0,
        'post_password' => '', 'post_name' => $rule['slug'], 'page_template' => '', 'page_uri' => $uri,
        'permalink' => $permalink, 'post_content' => $body,
    ];
}

function capture_read_only_snapshot($db, string $approval, $registered_ids, int $english_id): array {
    [$scope, $selection] = approved_selection($approval, $registered_ids, $english_id);
    require_capture(!is_multisite() && !wp_using_ext_object_cache(),
        'Expected single-site WordPress without an external object cache.');
    require_capture($db->get_var('SELECT @@in_transaction') === '0' && $db->last_error === '',
        'Expected a fresh MariaDB connection.');
    $connection = $db->get_var('SELECT CONNECTION_ID()');
    require_capture($connection !== null && $db->last_error === '', 'Database connection identity is unavailable.');
    require_capture($db->query('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') !== false
        && $db->query('START TRANSACTION READ ONLY, WITH CONSISTENT SNAPSHOT') !== false,
        'Could not start a read-only database snapshot.');
    try {
        $engines = read_rows($db, $db->prepare("SELECT ENGINE FROM information_schema.TABLES
            WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME IN (%s,%s,%s)", $db->posts, $db->postmeta, $db->options));
        require_capture(count($engines) === 3 && array_column($engines, 'ENGINE') === array_fill(0, 3, 'InnoDB'),
            'Expected transactional WordPress tables.');
        $homes = read_rows($db, "SELECT option_value FROM {$db->options} WHERE option_name='home' LIMIT 2");
        require_capture(array_column($homes, 'option_value') === [ORIGIN] && home_url() === ORIGIN,
            'Native WordPress site origin differs.');
        $notices = [];
        foreach ($selection as $url => $rule) {
            $notices[$url] = read_notice($db, $url, $rule);
        }
        require_capture($db->get_var('SELECT CONNECTION_ID()') === $connection && $db->last_error === ''
            && $db->get_var('SELECT @@in_transaction') === '1' && $db->last_error === '',
            'Database snapshot ended during readback.');
        $captured = gmdate('Y-m-d\TH:i:s\Z');
    } finally {
        require_capture($db->query('ROLLBACK') !== false, 'Could not close the read-only database snapshot.');
    }
    return [
        'schema' => CAPTURE_SCHEMA, 'site_origin' => ORIGIN, 'scope_sha256' => $scope,
        'forward_archive_sha256' => FORWARD_SHA256, 'approved_privacy_sha256' => hash('sha256', $approval),
        'captured_at_utc' => $captured, 'native_notice_readbacks' => $notices,
    ];
}

// Run only through the separately authorized, reviewed read-only WP-CLI bootstrap.
if (PHP_SAPI === 'cli' && defined('WP_CLI') && WP_CLI) {
    global $wpdb;
    $prior = $wpdb->suppress_errors(true);
    try {
        $approval = read_approval_file($args ?? []);
        $registered = defined('BSRE_OFFPLAN_LOCAL_PRIVACY_PAGE_IDS') ? BSRE_OFFPLAN_LOCAL_PRIVACY_PAGE_IDS : [];
        $english_id = defined('BSRE_PRIVACY_NOTICE_PAGE_ID') ? (int) BSRE_PRIVACY_NOTICE_PAGE_ID : 0;
        $capture = capture_read_only_snapshot($wpdb, $approval, $registered, $english_id);
        $encoded = json_encode($capture, JSON_UNESCAPED_SLASHES | JSON_THROW_ON_ERROR);
        require_capture(strlen($encoded) <= MAX_OUTPUT_BYTES, 'Capture exceeds the output bound.');
        $json = $encoded;
    } catch (\Throwable $error) {
        $json = null;
    } finally {
        $wpdb->suppress_errors($prior);
    }
    if ($json === null) {
        \WP_CLI::error('Native localized privacy capture held. Check the approved notice selection and read-only WordPress prerequisites.');
    } else {
        \WP_CLI::line($json);
    }
}
