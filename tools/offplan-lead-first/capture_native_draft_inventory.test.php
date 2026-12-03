<?php
/** Synthetic SQL/WordPress boundary checks. No services or hosts are contacted. */
define('ARRAY_A', 'ARRAY_A');
require __DIR__ . '/capture_native_draft_inventory.php';

use function BSRE\OffplanInventory\capture_read_only_snapshot;
use function BSRE\OffplanInventory\capture_cli;
use function BSRE\OffplanInventory\runtime_measurement_flags;
use function BSRE\OffplanInventory\runtime_route_ids;
use function BSRE\OffplanInventory\runtime_transport_flag;

function is_multisite() { return false; }
function wp_using_ext_object_cache() { return false; }
function home_url() { return 'https://blackswanrealestate.ae'; }
function site_url() { return $GLOBALS['fixture_site_url'] ?? home_url(); }
function wp_parse_url($url) { return parse_url($url); }
function get_page_uri($post) {
    return $post->post_parent === 26750 ? 'enquire/' . $post->post_name : $post->post_name;
}
function get_permalink($post) {
    return ($post->post_name === 'external' ? 'https://owner@blackswanrealestate.ae' : home_url())
        . '/' . get_page_uri($post) . '/';
}

#[AllowDynamicProperties]
class WP_Post {
    public function __construct($fields) {
        foreach ($fields as $field => $value) {
            $this->$field = $value;
        }
    }
}

final class SyntheticDatabase {
    public $options = 'fixture_options';
    public $posts = 'fixture_posts';
    public $postmeta = 'fixture_postmeta';
    public $last_error = '';
    public $actions = [];
    public $transaction = false;
    public $scenario;
    public $slug_checks = 0;
    public $runtime_options = [];

    public function __construct($scenario = '') { $this->scenario = $scenario; }
    public function prepare($query, ...$args) { return vsprintf($query, $args); }
    public function query($query) {
        $this->actions[] = $query;
        if ($query === 'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') {
            return 0;
        }
        if ($query === 'START TRANSACTION READ ONLY, WITH CONSISTENT SNAPSHOT') {
            $this->transaction = true;
            return 0;
        }
        if ($query === 'ROLLBACK') {
            $this->transaction = false;
            return 0;
        }
        throw new LogicException('Unexpected SQL statement');
    }

    public function get_var($query) {
        if ($query === 'SELECT @@in_transaction') {
            return $this->transaction ? '1' : '0';
        }
        if ($query === 'SELECT CONNECTION_ID()') {
            return $this->transaction && $this->scenario === 'reconnected' ? '41' : '40';
        }
        if ($query === "SELECT option_value FROM fixture_options WHERE option_name='home'" && $this->transaction) {
            return $this->scenario === 'wrong_home' ? 'https://example.invalid' : home_url();
        }
        if (str_starts_with($query, "SELECT COUNT(*) FROM fixture_posts WHERE post_type='page'") && $this->transaction) {
            return $this->scenario === 'truncated' ? '8' : '7';
        }
        throw new LogicException('Unexpected unprotected count');
    }

    public function get_results($query, $format) {
        if (!$this->transaction || $format !== ARRAY_A) {
            throw new LogicException('Read outside the snapshot');
        }
        if (str_contains($query, 'information_schema.TABLES')) {
            return [
                ['ENGINE' => $this->scenario === 'nontransactional' ? 'MyISAM' : 'InnoDB'],
                ['ENGINE' => 'InnoDB'], ['ENGINE' => 'InnoDB'],
            ];
        }
        if (str_contains($query, "WHERE option_name IN ('home','siteurl',")) {
            check(preg_replace('/\s+/', ' ', trim($query)) === 'SELECT option_name, option_value FROM fixture_options'
                . " WHERE option_name IN ('home','siteurl','bsre_offplan_country_page_ids_v1',"
                . "'bsre_offplan_regional_intake_page_ids_v1')", 'Runtime mode read unrelated options.');
            $options = $this->runtime_options + ['home' => home_url(), 'siteurl' => home_url()];
            $rows = [];
            foreach ($options as $name => $value) {
                $rows[] = ['option_name' => $name, 'option_value' => $value];
            }
            return $rows;
        }
        if (str_contains($query, 'FROM fixture_options')) {
            return [
                ['option_name' => 'home', 'option_value' => home_url()],
                ['option_name' => 'bsre_parent_draft', 'option_value' => '26750'],
                ['option_name' => 'bsre_draft_pages', 'option_value' => serialize(['off-plan' => 26751])],
                ['option_name' => 'bsre_offplan_country_page_ids_v1', 'option_value' =>
                    $this->scenario === 'bad_option' ? 'O:8:"stdClass":0:{}' : 'a:0:{}'],
            ];
        }
        if (str_contains($query, 'FROM fixture_posts AS selected')) {
            $this->slug_checks++;
            check(str_contains($query, "occupant.post_type IN ('page','attachment')")
                && str_contains($query, 'occupant.ID!=selected.ID')
                && str_contains($query, 'occupant.post_parent=0')
                && str_contains($query, 'OCTET_LENGTH(selected.post_password)=0')
                && !str_contains($query, 'occupant.post_status')
                && !str_contains($query, 'post_content') && !str_contains($query, 'post_title'),
                'Unexpected root slug occupancy projection.');
            check(preg_match('/occupant\.post_name=([a-z0-9-]+)\s/', $query, $slug) === 1
                && preg_match('/selected\.ID=(\d+)$/', $query, $selected) === 1,
                'Expected bound route and selected ID.');
            if ($this->scenario === 'slug_db_error') {
                $this->last_error = 'Fixture SQL failure';
                return null;
            }
            if ($this->scenario === 'missing_draft') {
                return [];
            }
            $password = match ($this->scenario) {
                'password_protected' => 'synthetic-secret',
                'whitespace_password' => ' ',
                default => '',
            };
            return [[
                'post_type' => 'page',
                'post_name' => $this->scenario === 'wrong_slug' ? 'different-slug' : $slug[1],
                'post_parent' => $this->scenario === 'not_root' ? '26750' : '0',
                'post_status' => $this->scenario === 'already_public' ? 'publish' : 'draft',
                'password_protected' => $password === '' ? '0' : '1',
                'slug_occupied' => $this->scenario === 'collision' && $selected[1] === '26865' ? '1' : '0',
            ]];
        }
        if (str_contains($query, 'FROM fixture_postmeta')) {
            return array_map(static function ($fields) {
                return array_combine(['post_id', 'meta_key', 'meta_value'], $fields);
            }, [
                [26750, '_bsre_parent', '1'], [26751, '_bsre_service', 'off-plan'],
                [26865, '_wp_page_template', 'default'], [53000, '_wp_desired_post_slug', 'archived-proposal'],
                [53000, '_wp_old_slug', 'unpublished-retired-route'],
            ]);
        }
        if (str_contains($query, "FROM fixture_posts WHERE post_type='page' ORDER BY ID")
            && !str_contains($query, 'post_content') && !str_contains($query, 'post_title')
            && str_contains($query, 'CASE WHEN OCTET_LENGTH(post_password)=0 THEN 0 ELSE 1 END')) {
            return array_map(static function ($fields) {
                return array_combine(['ID', 'post_parent', 'post_name', 'post_status', 'post_type', 'password_protected'], $fields);
            }, [
                [26750, 0, 'enquire', 'draft', 'page', 0], [26751, 26750, 'off-plan', 'publish', 'page', 0],
                [26865, 0, 'off-plan-dubai-en-in', 'draft', 'page', 0],
                [53000, 0, 'archived-proposal__trashed', 'trash', 'page', 0],
                [53001, 0, '', 'auto-draft', 'page', 0], [53002, 0, 'protected', 'private', 'page', 1],
                [53003, 0, $this->scenario === 'external' ? 'external' : 'custom-page',
                    $this->scenario === 'external' ? 'publish' : 'archival-status', 'page', 0],
            ]);
        }
        throw new LogicException('Unexpected query');
    }
}

function check($condition, $reason) {
    if (!$condition) {
        throw new RuntimeException($reason);
    }
}

$fixture = new SyntheticDatabase();
$result = capture_read_only_snapshot($fixture);
check($result['view']['row_count'] === 7 && array_column($result['pages'], 'post_status') === [
    'draft', 'publish', 'draft', 'trash', 'auto-draft', 'private', 'archival-status',
], 'Capture dropped a native status.');
check($result['pages'][1]['page_uri'] === 'enquire/off-plan'
    && $result['pages'][1]['public_permalink'] === home_url() . '/enquire/off-plan/'
    && $result['pages'][2]['page_template'] === '' && $result['pages'][5]['password_protected'] === true,
    'Native parent, link, template or password projection changed.');
check($result['pages'][3]['prior_slugs'] === ['unpublished-retired-route', 'archived-proposal']
    && json_encode($result['options']['bsre_offplan_country_page_ids_v1']) === '{}'
    && json_encode($result['options']['bsre_offplan_regional_intake_page_ids_v1']) === '{}',
    'Prior slugs or empty alias maps were lost.');
check($fixture->actions === [
    'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ', 'START TRANSACTION READ ONLY, WITH CONSISTENT SNAPSHOT', 'ROLLBACK',
], 'Unexpected SQL control order.');
foreach ([
    'reconnected' => 'Database snapshot ended', 'nontransactional' => 'Expected transactional WordPress tables',
    'truncated' => 'Native page count changed', 'bad_option' => 'Invalid native page registration',
    'external' => 'Unexpected native permalink',
] as $scenario => $expected) {
    $failed = new SyntheticDatabase($scenario);
    try {
        capture_read_only_snapshot($failed);
        throw new LogicException('Expected fixture rejection.');
    } catch (RuntimeException $error) {
        check(str_starts_with($error->getMessage(), $expected) && !$failed->transaction
            && end($failed->actions) === 'ROLLBACK', 'The requested failure or snapshot closure was not verified.');
    }
}

$selected_drafts = [
    ['path' => '/off-plan-dubai-en-de/', 'cms_page_id' => 53101],
    ['path' => '/off-plan-dubai-de-de/', 'cms_page_id' => 53102],
    ['path' => '/off-plan-dubai-en-fr/', 'cms_page_id' => 53103],
    ['path' => '/off-plan-dubai-fr-fr/', 'cms_page_id' => 53104],
    ['path' => '/off-plan-dubai-en-tw/', 'cms_page_id' => 53105],
    ['path' => '/off-plan-dubai-zh-hant-tw/', 'cms_page_id' => 53106],
    ['path' => '/off-plan-dubai-en-in/', 'cms_page_id' => 26865],
];
$selection_file = tempnam(sys_get_temp_dir(), 'bsre-slugs-');
check(is_string($selection_file), 'Could not create the synthetic selection fixture.');
try {
    file_put_contents($selection_file, json_encode($selected_drafts));
    $selection_pin = hash_file('sha256', $selection_file);
    $arguments = ['publish-slugs', $selection_file, strtoupper($selection_pin)];
    $available = new SyntheticDatabase();
    $receipt = capture_cli($available, $arguments);
    check($available->slug_checks === 7 && !$available->transaction
        && $available->actions === $fixture->actions
        && $receipt['schema'] === 'bsre.offplan.native-publish-slug-occupancy.v1'
        && $receipt['drafts'] === $selected_drafts && $receipt['selection_sha256'] === $selection_pin,
        'Selected native slug receipt differs.');
    foreach ([
        'collision' => 'A root page or attachment', 'slug_db_error' => 'Inventory read failed',
        'wrong_home' => 'Wrong site', 'reconnected' => 'Database snapshot ended',
        'missing_draft' => 'Selected native draft', 'wrong_slug' => 'Selected native draft',
        'not_root' => 'Selected native draft', 'already_public' => 'Selected native draft',
        'password_protected' => 'Selected native draft', 'whitespace_password' => 'Selected native draft',
    ] as $scenario => $expected) {
        $failed = new SyntheticDatabase($scenario);
        try {
            capture_cli($failed, $arguments);
            throw new LogicException('Expected slug fixture rejection.');
        } catch (RuntimeException $error) {
            check(str_starts_with($error->getMessage(), $expected) && !$failed->transaction
                && $failed->actions === $fixture->actions, 'Expected slug rejection with rollback.');
        }
    }
    foreach ([
        'empty' => [],
        'repeated_path' => [$selected_drafts[0], ['path' => $selected_drafts[0]['path'], 'cms_page_id' => 53109]],
        'repeated_id' => [$selected_drafts[0], ['path' => $selected_drafts[1]['path'], 'cms_page_id' => 53101]],
        'wrong_india_id' => [['path' => '/off-plan-dubai-en-in/', 'cms_page_id' => 53110]],
        'borrowed_india_id' => [['path' => '/off-plan-dubai-en-de/', 'cms_page_id' => 26865]],
        'protected_id' => [['path' => '/off-plan-dubai-en-de/', 'cms_page_id' => 26751]],
        'foreign_path' => [['path' => '/unreviewed/', 'cms_page_id' => 53110]],
        'string_id' => [['path' => '/off-plan-dubai-en-de/', 'cms_page_id' => '53101']],
        'wrong_pin' => $selected_drafts,
    ] as $scenario => $selection) {
        file_put_contents($selection_file, json_encode($selection));
        $pin = $scenario === 'wrong_pin' ? str_repeat('0', 64) : hash_file('sha256', $selection_file);
        $failed = new SyntheticDatabase();
        try {
            capture_cli($failed, ['publish-slugs', $selection_file, $pin]);
            throw new LogicException('Expected selection fixture rejection.');
        } catch (RuntimeException $error) {
            check($failed->actions === [], 'Invalid selection must fail before querying WordPress.');
        }
    }
} finally {
    unlink($selection_file);
}

$runtime = new SyntheticDatabase();
$bindings = capture_cli($runtime, ['runtime-bindings']);
check($bindings['schema'] === 'bsre.offplan.native-runtime-bindings.v1'
    && $bindings['scope'] === 'WORDPRESS_WP_CLI_RUNTIME_BINDINGS_ONLY'
    && $bindings['site_origin'] === home_url()
    && !$bindings['http_runtime_equivalence_verified'] && !$bindings['release_authorized']
    && $runtime->actions === $fixture->actions && !$runtime->transaction,
    'Runtime receipt lost its site identity, read-only scope or snapshot.');
foreach (['country_advertising_bindings', 'local_privacy_page_ids'] as $field) {
    check($bindings[$field]['defined'] === false && json_encode($bindings[$field]['routes']) === '{}',
        'Undefined runtime map must be distinguished from an empty configured map.');
}
check($bindings['country_transport'] === ['defined' => false, 'enabled' => false]
    && $bindings['measurement'] === ['available' => false, 'flags' => null]
    && $bindings['stored_alias_options']['bsre_offplan_country_page_ids_v1']['present'] === false
    && $bindings['stored_alias_options']['bsre_offplan_regional_intake_page_ids_v1']['present'] === false,
    'Missing runtime state must stay distinct from configured settings.');

foreach (['home', 'siteurl'] as $field) {
    $wrong_site = new SyntheticDatabase();
    $wrong_site->runtime_options[$field] = 'https://example.invalid';
    try {
        capture_cli($wrong_site, ['runtime-bindings']);
        throw new LogicException('Expected wrong stored site rejection.');
    } catch (RuntimeException $error) {
        check(str_starts_with($error->getMessage(), 'Wrong site') && $wrong_site->actions === $fixture->actions,
            'Wrong stored site must close the snapshot and hold.');
    }
}
$GLOBALS['fixture_site_url'] = 'https://example.invalid';
try {
    $wrong_effective_site = new SyntheticDatabase();
    capture_cli($wrong_effective_site, ['runtime-bindings']);
    throw new LogicException('Expected wrong effective site rejection.');
} catch (RuntimeException $error) {
    check(str_starts_with($error->getMessage(), 'Wrong site') && $wrong_effective_site->actions === $fixture->actions,
        'Wrong effective site must close the snapshot and hold.');
} finally {
    unset($GLOBALS['fixture_site_url']);
}

define('BSRE_OFFPLAN_COUNTRY_ADVERTISING_BINDING', [
    '/off-plan-dubai-en-de/' => 53101, '/off-plan-dubai-de-de/' => 53102,
    '/off-plan-dubai-en-fr/' => 53103, '/off-plan-dubai-en-tw/' => 53105,
]);
define('BSRE_OFFPLAN_LOCAL_PRIVACY_PAGE_IDS', [
    '/off-plan-dubai-de-de/' => 53201, '/off-plan-dubai-fr-fr/' => 53202, '/off-plan-dubai-zh-hant-tw/' => 53203,
]);
define('BSRE_OFFPLAN_COUNTRY_TRANSPORT_ENABLED', false);
$runtime->runtime_options = [
    'bsre_offplan_country_page_ids_v1' => serialize(['/off-plan-dubai-en-de/' => '53101']),
    'bsre_offplan_regional_intake_page_ids_v1' => serialize([]),
];
$configured = capture_cli($runtime, ['runtime-bindings']);
check($configured['country_advertising_bindings']['defined'] === true
    && (array) $configured['country_advertising_bindings']['routes'] === BSRE_OFFPLAN_COUNTRY_ADVERTISING_BINDING
    && $configured['local_privacy_page_ids']['defined'] === true
    && (array) $configured['local_privacy_page_ids']['routes'] === BSRE_OFFPLAN_LOCAL_PRIVACY_PAGE_IDS
    && $configured['country_transport'] === ['defined' => true, 'enabled' => false]
    && $configured['stored_alias_options']['bsre_offplan_country_page_ids_v1']['present'] === true
    && (array) $configured['stored_alias_options']['bsre_offplan_country_page_ids_v1']['routes']
        === ['/off-plan-dubai-en-de/' => 53101]
    && $configured['stored_alias_options']['bsre_offplan_regional_intake_page_ids_v1']['present'] === true
    && json_encode($configured['stored_alias_options']['bsre_offplan_regional_intake_page_ids_v1']['routes']) === '{}',
    'Configured constants and stored presence must retain their exact scope.');

foreach ([
    ['bsre_offplan_country_page_ids_v1', serialize(['/off-plan-dubai-hi-in/' => 53101])],
    ['bsre_offplan_country_page_ids_v1', serialize(['/off-plan-dubai-en-de/' => -1])],
    ['bsre_offplan_country_page_ids_v1', serialize(['/off-plan-dubai-en-de/' => 26865])],
    ['bsre_offplan_regional_intake_page_ids_v1', serialize(['/off-plan-dubai-hi-in/' => 26751])],
    ['bsre_offplan_regional_intake_page_ids_v1', serialize('synthetic-secret-invalid-map')],
] as [$option, $value]) {
    $invalid = new SyntheticDatabase();
    $invalid->runtime_options[$option] = $value;
    try {
        capture_cli($invalid, ['runtime-bindings']);
        throw new LogicException('Expected malformed stored alias rejection.');
    } catch (RuntimeException $error) {
        check($invalid->actions === $fixture->actions && !str_contains($error->getMessage(), 'synthetic-secret'),
            'Invalid option must close the snapshot without exposing its value.');
    }
}

$public_flags = ['enabled' => true, 'analytics_enabled' => false, 'advertising_enabled' => true];
$measured = runtime_measurement_flags(static fn() => $public_flags + [
    'ads_send_to' => 'synthetic-secret-destination', 'status_endpoint' => 'synthetic-secret-endpoint',
]);
check($measured === ['available' => true, 'flags' => $public_flags],
    'Runtime receipt must retain only the three public measurement booleans.');
check(runtime_transport_flag(true, true) === ['defined' => true, 'enabled' => true],
    'Configured transport must preserve the exact boolean.');
foreach ([
    static fn() => runtime_transport_flag('1', true),
    static fn() => runtime_measurement_flags(static fn() => ['enabled' => 'true']),
    static fn() => runtime_route_ids(['/wrong/' => 1], ['/right/']),
    static fn() => runtime_route_ids(['/right/' => '1'], ['/right/']),
    static fn() => runtime_route_ids(['/right/' => 1, '/also/' => 1], ['/right/', '/also/']),
] as $invalid) {
    try {
        $invalid();
        throw new LogicException('Expected malformed runtime constant or setting rejection.');
    } catch (RuntimeException $error) {
        check(str_contains($error->getMessage(), 'Expected') || str_contains($error->getMessage(), 'Unexpected')
            || str_contains($error->getMessage(), 'unique positive integers'), 'Unexpected runtime hold reason.');
    }
}

define('BSRE_PRIVACY_NOTICE_PAGE_ID', 53201);
try {
    $shared_notice = new SyntheticDatabase();
    capture_cli($shared_notice, ['runtime-bindings']);
    throw new LogicException('Expected shared English notice ID rejection.');
} catch (RuntimeException $error) {
    check($error->getMessage() === 'A localized binding uses the shared English notice ID.'
        && $shared_notice->actions === $fixture->actions, 'The shared notice must close the snapshot and hold.');
}

if (($argv[1] ?? '') === '--emit-synthetic') {
    echo json_encode($result, JSON_UNESCAPED_SLASHES) . PHP_EOL;
} else {
    echo "Native inventory capture fixture passed\n";
}
