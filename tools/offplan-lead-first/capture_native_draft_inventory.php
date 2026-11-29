<?php
/** WP-CLI-only capture for the private off-plan native inventory checker. */

namespace BSRE\OffplanInventory;

const ORIGIN = 'https://blackswanrealestate.ae';
const COUNTRY_MAP = 'bsre_offplan_country_page_ids_v1';
const REGIONAL_MAP = 'bsre_offplan_regional_intake_page_ids_v1';
const PAGE_LIMIT = 2000;
const META_LIMIT = 12000;
const OUTPUT_LIMIT = 1000000;

function require_capture($condition, $message) {
    if (!$condition) {
        throw new \RuntimeException($message);
    }
}

function positive_id($value) {
    require_capture(is_int($value) || is_string($value), 'Invalid registered page ID.');
    $id = filter_var($value, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
    require_capture($id !== false, 'Invalid registered page ID.');
    return $id;
}

function read_rows($db, $query) {
    $rows = $db->get_results($query, ARRAY_A);
    require_capture(is_array($rows) && $db->last_error === '', 'Inventory read failed.');
    return $rows;
}

function read_option_array($encoded) {
    $array = @unserialize($encoded, ['allowed_classes' => false, 'max_depth' => 4]);
    require_capture(is_array($array), 'Invalid native page registration or alias map.');
    return $array;
}

function read_alias_map($options, $name) {
    $result = [];
    foreach (isset($options[$name]) ? read_option_array($options[$name]) : [] as $path => $value) {
        require_capture(is_string($path) && preg_match('~^/[a-z0-9/-]+/$~D', $path), 'Invalid native alias path.');
        $result[$path] = positive_id($value);
    }
    return (object) $result;
}

function native_permalink($page) {
    if ($page->post_status !== 'publish') {
        return null;
    }
    $url = get_permalink($page);
    $parts = is_string($url) ? wp_parse_url($url) : false;
    require_capture(is_array($parts) && ($parts['scheme'] ?? '') === 'https'
        && ($parts['host'] ?? '') === 'blackswanrealestate.ae'
        && !isset($parts['user']) && !isset($parts['pass']) && !isset($parts['port']) && !isset($parts['fragment'])
        && (!isset($parts['query']) || $parts['query'] === 'page_id=' . $page->ID), 'Unexpected native permalink.');
    return $url;
}

function capture($db) {
    $option_rows = read_rows($db, "SELECT option_name, option_value FROM {$db->options}
        WHERE option_name IN ('home','bsre_parent_draft','bsre_draft_pages','" . COUNTRY_MAP . "','" . REGIONAL_MAP . "')");
    $options = array_column($option_rows, 'option_value', 'option_name');
    require_capture(count($options) === count($option_rows) && ($options['home'] ?? '') === ORIGIN
        && home_url() === ORIGIN && isset($options['bsre_draft_pages'], $options['bsre_parent_draft']),
        'Wrong site or incomplete native page registration.');
    $services = read_option_array($options['bsre_draft_pages']);
    $alias_options = [
        'bsre_parent_draft' => positive_id($options['bsre_parent_draft']),
        'bsre_draft_pages_offplan_id' => positive_id($services['off-plan'] ?? null),
        COUNTRY_MAP => read_alias_map($options, COUNTRY_MAP),
        REGIONAL_MAP => read_alias_map($options, REGIONAL_MAP),
    ];
    $count = $db->get_var("SELECT COUNT(*) FROM {$db->posts} WHERE post_type='page'");
    require_capture($db->last_error === '' && is_numeric($count)
        && (int) $count > 0 && (int) $count <= PAGE_LIMIT, 'Native page count is invalid or exceeds the capture limit.');
    $posts = read_rows($db, "SELECT ID, post_parent, post_name, post_status, post_type,
        CASE WHEN post_password='' THEN 0 ELSE 1 END AS password_protected
        FROM {$db->posts} WHERE post_type='page' ORDER BY ID LIMIT " . (PAGE_LIMIT + 1));
    require_capture(count($posts) === (int) $count, 'Native page count changed.');
    $meta_rows = read_rows($db, "SELECT m.post_id, m.meta_key, m.meta_value
        FROM {$db->postmeta} m JOIN {$db->posts} p ON p.ID=m.post_id
        WHERE p.post_type='page' AND m.meta_key IN
        ('_wp_page_template','_bsre_service','_bsre_parent','_wp_old_slug','_wp_desired_post_slug')
        ORDER BY m.meta_id LIMIT " . (META_LIMIT + 1));
    require_capture(count($meta_rows) <= META_LIMIT, 'Native page metadata exceeds the capture limit.');
    $meta = [];
    foreach ($meta_rows as $row) {
        require_capture(strlen($row['meta_value']) <= 1024, 'Native page metadata value exceeds the capture limit.');
        $meta[(int) $row['post_id']][$row['meta_key']][] = $row['meta_value'];
    }
    $pages = [];
    foreach ($posts as $row) {
        $id = (int) $row['ID'];
        $data = $meta[$id] ?? [];
        $templates = $data['_wp_page_template'] ?? [];
        require_capture(count($templates) <= 1, 'Duplicate WordPress page template value.');
        $template = $templates[0] ?? '';
        $page = new \WP_Post((object) ($row + ['post_password' => $row['password_protected'] ? '*' : '']));
        $uri = get_page_uri($page);
        require_capture(is_string($uri), 'Native page URI is unavailable.');
        $pages[] = [
            'id' => $id, 'post_parent' => (int) $row['post_parent'], 'post_name' => $row['post_name'],
            'post_status' => $row['post_status'], 'page_uri' => trim($uri, '/'),
            'page_template' => $template === 'default' ? '' : $template,
            'password_protected' => (bool) $row['password_protected'],
            'public_permalink' => native_permalink($page),
            'bsre_service_meta' => $data['_bsre_service'] ?? [], 'bsre_parent_meta' => $data['_bsre_parent'] ?? [],
            'prior_slugs' => array_merge($data['_wp_old_slug'] ?? [], $data['_wp_desired_post_slug'] ?? []),
        ];
    }
    return [
        'schema' => 'bsre.offplan.native-draft-readback.v1', 'site_origin' => ORIGIN,
        'captured_at_utc' => gmdate('Y-m-d H:i:s') . ' UTC',
        'view' => ['source' => 'AUTHENTICATED_WORDPRESS_NATIVE_PAGES', 'post_type' => 'page',
            'post_status' => 'ALL_INCLUDING_TRASH_AUTO_DRAFT_AND_CUSTOM', 'filters' => [],
            'complete' => true, 'row_count' => (int) $count],
        'options' => $alias_options, 'pages' => $pages,
    ];
}

function capture_read_only_snapshot($db) {
    require_capture(!is_multisite() && !wp_using_ext_object_cache(), 'Expected single-site WordPress without an external object cache.');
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
        $result = capture($db);
        require_capture($db->get_var('SELECT CONNECTION_ID()') === $connection && $db->last_error === ''
            && $db->get_var('SELECT @@in_transaction') === '1' && $db->last_error === '', 'Database snapshot ended during readback.');
    } finally {
        require_capture($db->query('ROLLBACK') !== false, 'Could not close the read-only database snapshot.');
    }
    return $result;
}

if (PHP_SAPI === 'cli' && defined('WP_CLI') && WP_CLI) {
    global $wpdb;
    $prior = $wpdb->suppress_errors(true);
    try {
        $json = wp_json_encode(capture_read_only_snapshot($wpdb), JSON_UNESCAPED_SLASHES);
        require_capture(is_string($json) && strlen($json) <= OUTPUT_LIMIT, 'Native inventory encoding failed or exceeds the capture size.');
        \WP_CLI::line($json);
    } catch (\Throwable $error) {
        \WP_CLI::error('Native inventory capture held. Check the authorized WordPress database and capture prerequisites.');
    } finally {
        $wpdb->suppress_errors($prior);
    }
}
