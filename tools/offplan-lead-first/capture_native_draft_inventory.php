<?php
/** WP-CLI-only capture for the private off-plan native inventory checker. */

namespace BSRE\OffplanInventory;

const ORIGIN = 'https://blackswanrealestate.ae';
const COUNTRY_MAP = 'bsre_offplan_country_page_ids_v1';
const REGIONAL_MAP = 'bsre_offplan_regional_intake_page_ids_v1';
const PAGE_LIMIT = 2000;
const META_LIMIT = 12000;
const OUTPUT_LIMIT = 1000000;
const INDIA_DRAFT_ID = 26865;
const INDIA_DRAFT_PATH = '/off-plan-dubai-en-in/';
const PLANNED_ROOT_PATHS = [
    '/off-plan-dubai-en-de/', '/off-plan-dubai-de-de/',
    '/off-plan-dubai-en-fr/', '/off-plan-dubai-fr-fr/',
    '/off-plan-dubai-en-tw/', '/off-plan-dubai-zh-hant-tw/',
    '/off-plan-dubai-ar-ae/', '/off-plan-dubai-hi-in/', INDIA_DRAFT_PATH,
];
const REGIONAL_INTAKE_PATHS = ['/off-plan-dubai-ar-ae/', '/off-plan-dubai-hi-in/'];
const COUNTRY_ADVERTISING_PATHS = [
    '/off-plan-dubai-en-de/', '/off-plan-dubai-de-de/', '/off-plan-dubai-en-fr/', '/off-plan-dubai-en-tw/',
];
const LOCAL_PRIVACY_PATHS = [
    '/off-plan-dubai-de-de/', '/off-plan-dubai-fr-fr/', '/off-plan-dubai-zh-hant-tw/',
];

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
        CASE WHEN OCTET_LENGTH(post_password)=0 THEN 0 ELSE 1 END AS password_protected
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

function read_publish_selection($filename, $sha256) {
    require_capture(preg_match('/\A[0-9a-f]{64}\z/i', $sha256) === 1
        && stream_is_local($filename) && is_file($filename), 'Expected a local, hash-pinned draft selection.');
    $contents = file_get_contents($filename, false, null, 0, 8193);
    require_capture(is_string($contents) && strlen($contents) <= 8192
        && hash_equals(strtolower($sha256), hash('sha256', $contents)), 'Draft selection size or hash differs.');
    $selection = json_decode($contents, true, 8, JSON_THROW_ON_ERROR);
    require_capture(is_array($selection) && array_is_list($selection) && $selection
        && count($selection) <= count(PLANNED_ROOT_PATHS), 'Expected a nonempty list of selected drafts.');
    $paths = [];
    $ids = [];
    foreach ($selection as $draft) {
        require_capture(is_array($draft) && count($draft) === 2
            && isset($draft['path'], $draft['cms_page_id'])
            && in_array($draft['path'], PLANNED_ROOT_PATHS, true)
            && is_int($draft['cms_page_id']) && $draft['cms_page_id'] > 0,
            'Expected an approved root path and native page ID.');
        $path = $draft['path'];
        $id = $draft['cms_page_id'];
        require_capture(!isset($paths[$path]) && !isset($ids[$id])
            && $id !== 26750 && $id !== 26751
            && ($path === INDIA_DRAFT_PATH) === ($id === INDIA_DRAFT_ID),
            'Draft selection repeats an identity or changes a protected page binding.');
        $paths[$path] = true;
        $ids[$id] = true;
    }
    return $selection;
}

function capture_publish_slugs($db, $selection, $sha256) {
    $home = $db->get_var("SELECT option_value FROM {$db->options} WHERE option_name='home'");
    require_capture($home === ORIGIN && $db->last_error === '' && home_url() === ORIGIN, 'Wrong site for draft slug readback.');
    foreach ($selection as $draft) {
        $id = $draft['cms_page_id'];
        $slug = trim($draft['path'], '/');
        $rows = read_rows($db, $db->prepare("SELECT selected.post_type, selected.post_name, selected.post_parent,
            selected.post_status, CASE WHEN OCTET_LENGTH(selected.post_password)=0 THEN 0 ELSE 1 END AS password_protected,
            EXISTS (SELECT 1 FROM {$db->posts} AS occupant WHERE occupant.post_name=%s
                AND occupant.post_type IN ('page','attachment') AND occupant.ID!=selected.ID
                AND occupant.post_parent=0) AS slug_occupied
            FROM {$db->posts} AS selected WHERE selected.ID=%d", $slug, $id));
        require_capture(count($rows) === 1 && $rows[0]['post_type'] === 'page'
            && $rows[0]['post_name'] === $slug && (string) $rows[0]['post_parent'] === '0'
            && $rows[0]['post_status'] === 'draft' && (string) $rows[0]['password_protected'] === '0',
            'Selected native draft identity differs.');
        require_capture((string) $rows[0]['slug_occupied'] === '0', 'A root page or attachment occupies the selected slug.');
    }
    return [
        'schema' => 'bsre.offplan.native-publish-slug-occupancy.v1',
        'scope' => 'ROOT_PAGE_AND_ATTACHMENT_OCCUPANCY_ONLY',
        'site_origin' => ORIGIN, 'captured_at_utc' => gmdate('Y-m-d H:i:s') . ' UTC',
        'selection_sha256' => strtolower($sha256), 'drafts' => $selection,
    ];
}

function runtime_route_ids($bindings, array $allowed_paths, bool $stored = false): array {
    require_capture(is_array($bindings), 'Expected a runtime route-to-ID map.');
    $routes = [];
    foreach ($bindings as $path => $id) {
        require_capture(in_array($path, $allowed_paths, true), 'Unexpected runtime route path.');
        if ($stored && is_string($id) && preg_match('/\A[1-9][0-9]*\z/', $id)) {
            $id = positive_id($id);
        }
        require_capture(is_int($id) && $id > 0 && !in_array($id, $routes, true),
            'Runtime route IDs must be unique positive integers.');
        $routes[$path] = $id;
    }
    return $routes;
}

function runtime_transport_flag($value, bool $defined): array {
    require_capture(is_bool($value), 'Expected a boolean country transport flag.');
    return ['defined' => $defined, 'enabled' => $value];
}

function runtime_measurement_flags(?callable $public_configuration): array {
    if ($public_configuration === null) {
        return ['available' => false, 'flags' => null];
    }
    $settings = $public_configuration();
    require_capture(is_array($settings), 'Expected the public measurement configuration.');
    $flags = [];
    foreach (['enabled', 'analytics_enabled', 'advertising_enabled'] as $name) {
        require_capture(is_bool($settings[$name] ?? null), 'Expected a boolean public measurement setting.');
        $flags[$name] = $settings[$name];
    }
    return ['available' => true, 'flags' => $flags];
}

function capture_runtime_bindings($db): array {
    $option_rows = read_rows($db, "SELECT option_name, option_value FROM {$db->options}
        WHERE option_name IN ('home','siteurl','" . COUNTRY_MAP . "','" . REGIONAL_MAP . "')");
    $options = array_column($option_rows, 'option_value', 'option_name');
    require_capture(count($options) === count($option_rows) && ($options['home'] ?? '') === ORIGIN
        && ($options['siteurl'] ?? '') === ORIGIN && home_url() === ORIGIN && site_url() === ORIGIN,
        'Wrong site for runtime bindings readback.');

    $country_paths = array_diff(PLANNED_ROOT_PATHS, REGIONAL_INTAKE_PATHS, [INDIA_DRAFT_PATH]);
    $country_ids = isset($options[COUNTRY_MAP])
        ? runtime_route_ids(read_option_array($options[COUNTRY_MAP]), $country_paths, true) : [];
    $regional_ids = isset($options[REGIONAL_MAP])
        ? runtime_route_ids(read_option_array($options[REGIONAL_MAP]), REGIONAL_INTAKE_PATHS, true) : [];
    require_capture(!array_intersect($country_ids, $regional_ids), 'Stored runtime route maps reuse a page ID.');
    require_capture(!array_intersect($country_ids + $regional_ids, [26750, 26751, 26752, 26753, 26754, 26755, INDIA_DRAFT_ID]),
        'A stored runtime route uses a protected page ID.');

    $advertising_defined = defined('BSRE_OFFPLAN_COUNTRY_ADVERTISING_BINDING');
    $privacy_defined = defined('BSRE_OFFPLAN_LOCAL_PRIVACY_PAGE_IDS');
    $transport_defined = defined('BSRE_OFFPLAN_COUNTRY_TRANSPORT_ENABLED');
    $advertising = $advertising_defined
        ? runtime_route_ids(\BSRE_OFFPLAN_COUNTRY_ADVERTISING_BINDING, COUNTRY_ADVERTISING_PATHS) : [];
    $privacy = $privacy_defined ? runtime_route_ids(\BSRE_OFFPLAN_LOCAL_PRIVACY_PAGE_IDS, LOCAL_PRIVACY_PATHS) : [];
    $english_notice_id = defined('BSRE_PRIVACY_NOTICE_PAGE_ID') ? (int) \BSRE_PRIVACY_NOTICE_PAGE_ID : 0;
    require_capture(!in_array($english_notice_id, $privacy, true), 'A localized binding uses the shared English notice ID.');
    $public_configuration = 'BSRE\\Enquiries\\measurement_public_configuration';

    return [
        'schema' => 'bsre.offplan.native-runtime-bindings.v1',
        'scope' => 'WORDPRESS_WP_CLI_RUNTIME_BINDINGS_ONLY',
        'site_origin' => ORIGIN,
        'captured_at_utc' => gmdate('Y-m-d H:i:s') . ' UTC',
        'country_advertising_bindings' => ['defined' => $advertising_defined, 'routes' => (object) $advertising],
        'local_privacy_page_ids' => ['defined' => $privacy_defined, 'routes' => (object) $privacy],
        'country_transport' => runtime_transport_flag(
            $transport_defined ? \BSRE_OFFPLAN_COUNTRY_TRANSPORT_ENABLED : false, $transport_defined
        ),
        'stored_alias_options' => [
            COUNTRY_MAP => ['present' => isset($options[COUNTRY_MAP]), 'routes' => (object) $country_ids],
            REGIONAL_MAP => ['present' => isset($options[REGIONAL_MAP]), 'routes' => (object) $regional_ids],
        ],
        'measurement' => runtime_measurement_flags(function_exists($public_configuration) ? $public_configuration : null),
        'http_runtime_equivalence_verified' => false,
        'release_authorized' => false,
    ];
}

function require_receiver_file(string $relative, array $pins, array $functions): void {
    require_capture(defined('WP_PLUGIN_DIR') && is_string(\WP_PLUGIN_DIR),
        'WordPress plugin path is unavailable.');
    $file = realpath(\WP_PLUGIN_DIR . '/bsre-enquiries/' . $relative);
    require_capture(is_string($file) && is_file($file) && is_readable($file)
        && in_array(@hash_file('sha256', $file), $pins, true), 'Expected reviewed receiver code in the plugin directory.');
    foreach ($functions as $function) {
        $symbol = 'BSRE\\Enquiries\\' . $function;
        require_capture(function_exists($symbol) && realpath((new \ReflectionFunction($symbol))->getFileName()) === $file,
            'Expected the reviewed receiver code to be loaded.');
    }
}

function capture_receiver_binding($db): array {
    $rows = read_rows($db, "SELECT option_name, option_value FROM {$db->options} WHERE option_name IN ('home','siteurl')");
    $options = array_column($rows, 'option_value', 'option_name');
    require_capture(count($rows) === 2 && ($options['home'] ?? '') === ORIGIN
        && ($options['siteurl'] ?? '') === ORIGIN && home_url() === ORIGIN && site_url() === ORIGIN,
        'Wrong site for receiver binding readback.');
    require_receiver_file('bsre-enquiries.php', [
        '9a0bd37545bd0da326d592bae7ac78eff0a8b79085bd4b1542d65289d627855b',
        '0692722c8039f233284bea74c5ea76bf86c4ea2ea4eb1eb08bcc24f209f96b1f',
    ], ['ready', 'receive', 'send_envelope']);
    require_receiver_file('includes/protocol.php', [
        '347fb027ff4f5288fcd0844e67ad7f6b6aa971ba3460952d90bbec2d23737e54',
    ], ['valid_receiver']);

    $setting = 'BSRE_LEAD_RECEIVER_URL';
    require_capture(defined($setting), 'Receiver URL setting is unavailable.');
    // The reviewed functions check the global definition and resolve this name inside their namespace.
    $local_setting = 'BSRE\\Enquiries\\' . $setting;
    $url = constant(defined($local_setting) ? $local_setting : $setting);
    require_capture(is_string($url) && \BSRE\Enquiries\valid_receiver($url), 'Receiver URL setting has an unexpected shape.');
    return [
        'schema' => 'bsre.offplan.wordpress-effective-receiver-capture.v1',
        'site_origin' => ORIGIN,
        'setting' => $setting,
        'receiver_url_sha256' => hash('sha256', $url),
        'observed_at_utc' => gmdate('Y-m-d\TH:i:s\Z'),
    ];
}

function capture_read_only_snapshot($db, $reader = __NAMESPACE__ . '\\capture') {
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
        $result = $reader($db);
        require_capture($db->get_var('SELECT CONNECTION_ID()') === $connection && $db->last_error === ''
            && $db->get_var('SELECT @@in_transaction') === '1' && $db->last_error === '', 'Database snapshot ended during readback.');
    } finally {
        require_capture($db->query('ROLLBACK') !== false, 'Could not close the read-only database snapshot.');
    }
    return $result;
}

function capture_cli($db, $arguments) {
    if ($arguments === []) {
        return capture_read_only_snapshot($db);
    }
    if ($arguments === ['runtime-bindings']) {
        return capture_read_only_snapshot($db, __NAMESPACE__ . '\\capture_runtime_bindings');
    }
    if ($arguments === ['receiver-binding']) {
        return capture_read_only_snapshot($db, __NAMESPACE__ . '\\capture_receiver_binding');
    }
    require_capture(count($arguments) === 3 && $arguments[0] === 'publish-slugs', 'Unexpected capture arguments.');
    $selection = read_publish_selection($arguments[1], $arguments[2]);
    return capture_read_only_snapshot($db, static function ($db) use ($selection, $arguments) {
        return capture_publish_slugs($db, $selection, $arguments[2]);
    });
}

if (PHP_SAPI === 'cli' && defined('WP_CLI') && WP_CLI) {
    global $wpdb;
    $prior = $wpdb->suppress_errors(true);
    try {
        $json = wp_json_encode(capture_cli($wpdb, $args ?? []), JSON_UNESCAPED_SLASHES);
        require_capture(is_string($json) && strlen($json) <= OUTPUT_LIMIT, 'Native inventory encoding failed or exceeds the capture size.');
        \WP_CLI::line($json);
    } catch (\Throwable $error) {
        \WP_CLI::error('Native inventory capture held. Check the authorized WordPress database and capture prerequisites.');
    } finally {
        $wpdb->suppress_errors($prior);
    }
}
