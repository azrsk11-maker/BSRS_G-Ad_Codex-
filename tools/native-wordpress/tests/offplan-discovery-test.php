<?php
/** Synthetic WordPress hook checks. No website bootstrap. */
define('ABSPATH', __DIR__);
$enabled = !in_array('--disabled', $argv, true);
define('BSRE_OFFPLAN_DISCOVERY_EXCLUSION_ENABLED', $enabled);
$origin = 'https://blackswanrealestate.ae';
$hooks = [];
$pages = [
    26751 => ['page', 'publish', 'enquire/off-plan'],
    26752 => ['page', 'publish', 'enquire/resale'],
    26753 => ['page', 'publish', 'enquire/rent'],
    26865 => ['page', 'draft', 'off-plan-dubai-en-in'],
    32000 => ['page', 'publish', 'off-plan-dubai-en-de'],
    32001 => ['page', 'publish', 'off-plan-dubai-de-de-replaced'],
    32002 => ['post', 'publish', 'off-plan-dubai-en-fr'],
    32003 => ['page', 'publish', 'off-plan-dubai-ar-ae'],
    32004 => ['page', 'private', 'off-plan-dubai-hi-in'],
    32010 => ['page', 'publish', 'market-guide'],
];
$options = [
    'bsre_offplan_country_page_ids_v1' => [
        '/off-plan-dubai-en-de/' => '32000',
        '/off-plan-dubai-de-de/' => 32001,
        '/off-plan-dubai-en-fr/' => 32002,
        '/off-plan-dubai-fr-fr/' => 26753,
        '/market-guide/' => 32010,
    ],
    'bsre_offplan_regional_intake_page_ids_v1' => [
        '/off-plan-dubai-ar-ae/' => 32003,
        '/off-plan-dubai-hi-in/' => 32004,
    ],
];
$admin = false;
$editor = false;
$checks = 0;
function home_url($path) { return $GLOBALS['origin'] . $path; }
function get_option($key, $fallback) { return $GLOBALS['options'][$key] ?? $fallback; }
function get_post_type($id) { return $GLOBALS['pages'][$id][0] ?? false; }
function get_post_status($id) { return $GLOBALS['pages'][$id][1] ?? false; }
function get_page_uri($id) { return $GLOBALS['pages'][$id][2] ?? false; }
function current_user_can($cap) { return $cap === 'edit_pages' && $GLOBALS['editor']; }
function is_admin() { return $GLOBALS['admin']; }
function wp_parse_url($url) { return parse_url($url); }
function add_action($name, $fn) { $GLOBALS['hooks'][$name] = $fn; }
function add_filter($name, $fn, $priority = 10, $accepted = 1) { $GLOBALS['hooks'][$name] = $fn; }
function remove_filter($name, $fn) {
    if (($GLOBALS['hooks'][$name] ?? null) === $fn) unset($GLOBALS['hooks'][$name]);
}
class WP_Query {
    public function __construct(public array $vars, private bool $main = true, private bool $search = false,
        private bool $feed = false, private bool $singular = false) {}
    public function get($key) { return $this->vars[$key] ?? null; }
    public function set($key, $value) { $this->vars[$key] = $value; }
    public function is_main_query() { return $this->main; }
    public function is_search() { return $this->search; }
    public function is_feed() { return $this->feed; }
    public function is_singular() { return $this->singular; }
}
function same($expected, $actual, $case) {
    if ($expected !== $actual) throw new RuntimeException($case);
    $GLOBALS['checks']++;
}
require dirname(__DIR__) . '/offplan-discovery.php';
if (!$enabled) {
    same([], $hooks, 'disabled flag must register zero hooks');
    echo "Off-plan discovery disabled check passed\n";
    exit;
}
use function BSRE\NativePlanning\offplan_discovery_ids;
$excluded = [26751, 32000, 32003];
same($excluded, offplan_discovery_ids(), 'Only published, exact native off-plan page IDs are excluded');
$pages[26865][1] = 'publish';
same([26751, 26865, 32000, 32003], offplan_discovery_ids(), 'A published, fixed India ID enters the review scope');
$pages[26865][1] = 'draft';
$initial = ['post__in' => [26751, 32010], 'post__not_in' => [77, 32000]];
$filtered = ['post__in' => [32010], 'post__not_in' => [77, 32000, 26751, 32003]];
foreach ([new WP_Query($initial, search: true), new WP_Query($initial, feed: true)] as $query) {
    $hooks['pre_get_posts']($query);
    same($filtered, $query->vars, 'Public discovery keeps the ordinary included item and prior exclusion');
}
foreach ([new WP_Query($initial, singular: true), new WP_Query($initial, main: false, search: true),
    new WP_Query($initial, feed: true, singular: true)] as $query) {
    $hooks['pre_get_posts']($query);
    same($initial, $query->vars, 'Primary direct page, secondary queries and singular feed use their original data');
}
$admin = true;
$query = new WP_Query($initial, search: true);
$hooks['pre_get_posts']($query);
same($initial, $query->vars, 'Admin main search is preserved');
$admin = false;
foreach (['rest_post_search_query', 'rest_page_query'] as $hook) {
    same(true, isset($hooks[$hook]), "$hook must filter its public collection");
    same($filtered, $hooks[$hook]($initial), "$hook respects exact exclusions and existing query constraints");
    same(['post__not_in' => $excluded], $hooks[$hook]([]), "$hook filters the default public collection");
    same([0], $hooks[$hook](['post__in' => [26751]])['post__in'],
        "$hook keeps a fully excluded explicit include list empty");
    $editor = true;
    same($initial, $hooks[$hook]($initial), "$hook preserves the editor collection");
    $editor = false;
}
same($filtered, $hooks['wp_sitemaps_posts_query_args']($initial, 'page'), 'Core page sitemap only');
same($initial, $hooks['wp_sitemaps_posts_query_args']($initial, 'post'), 'Core post sitemap is preserved');
same([77, 32000, 26751, 32003], $hooks['aioseo_sitemap_exclude_posts']([77, 32000], 'general'),
    'AIOSEO existing exclusions and exact page IDs coexist');
same([77], $hooks['aioseo_sitemap_exclude_posts']([77], 'video'), 'AIOSEO unrelated sitemap types are preserved');

same([77, '26751', 32000, 32003], $hooks['wp_list_pages_excludes']([77, '26751']),
    'Classic automatic list extends the existing exclusions without duplicates');
$menu_item = static function ($id, $parent, $url, $page_id = null, $classes = []) {
    return (object) [
        'ID' => $id, 'menu_item_parent' => $parent, 'url' => $url, 'classes' => $classes,
        'type' => $page_id === null ? 'custom' : 'post_type',
        'object' => $page_id === null ? 'custom' : 'page', 'object_id' => $page_id,
    ];
};
$menu = [
    $menu_item(1, 0, '/market-guide/', null, ['menu-item-has-children', 'keep']),
    $menu_item(2, 1, '/old-saved-url/', 26751),
    $menu_item(3, 2, '/enquire/resale/'),
    $menu_item(4, 0, '//blackswanrealestate.ae/enquire/off-plan/?fixture=1#form'),
    $menu_item(5, 0, 'https://external.invalid/enquire/off-plan/'),
    $menu_item(6, 0, '/enquire/off-plan-other/'),
    $menu_item(7, 0, 'https://blackswanrealestate.ae:8443/enquire/off-plan/'),
    $menu_item(8, 0, '/ordinary-parent/', null, ['menu-item-has-children', 'keep']),
    $menu_item(9, 8, '/off-plan-dubai-en-de/'),
];
$rendered = array_values($hooks['wp_nav_menu_objects']($menu));
same([1, 3, 5, 6, 7, 8], array_column($rendered, 'ID'), 'Assigned menu drops only exact paid destinations');
same(1, $rendered[1]->menu_item_parent, 'Legacy child moves to the nearest visible ancestor');
same(2, $menu[2]->menu_item_parent, 'The source menu object stays unchanged');
same(['keep'], $rendered[5]->classes, 'Ordinary link loses the empty submenu indicator');
$admin = true;
same($menu, $hooks['wp_nav_menu_objects']($menu), 'Admin sees the underlying menu assignments');
same([77], $hooks['wp_list_pages_excludes']([77]), 'Admin list exclusions stay unchanged');
$admin = false;

$page_nodes = [
    (object) ['ID' => 201, 'post_parent' => 0, 'ancestors' => []],
    (object) ['ID' => 26751, 'post_parent' => 201, 'ancestors' => [201]],
    (object) ['ID' => 32010, 'post_parent' => 26751, 'ancestors' => [26751, 201]],
];
$original_block = ['render_callback' => static function () use ($page_nodes) {
    return array_values(isset($GLOBALS['hooks']['get_pages'])
        ? $GLOBALS['hooks']['get_pages']($page_nodes) : $page_nodes);
}];
same($original_block, $hooks['register_block_type_args']($original_block, 'core/latest-posts'),
    'Unrelated block registration is preserved');
$block_render = $hooks['register_block_type_args']($original_block, 'core/page-list')['render_callback'];
$rendered_pages = $block_render([], '', null);
same([201, 32010], array_column($rendered_pages, 'ID'), 'Native Page List omits the exact paid page');
same(201, $rendered_pages[1]->post_parent, 'Page List retains the ordinary descendant');
same([26751, 201], $rendered_pages[1]->ancestors, 'Descendant keeps its original permalink ancestry');
same(26751, $page_nodes[2]->post_parent, 'Directly retrieved page remains unchanged');
same(false, isset($hooks['get_pages']), 'Standalone get_pages does not inherit the block filter');
$scoped_pages = $block_render(['parentPageID' => 26751], '', null);
same(26751, $scoped_pages[1]->post_parent, 'An explicit parent block still lists its ordinary children');
$throwing_render = ['render_callback' => static function () { throw new RuntimeException('fixture render interrupted'); }];
$throwing_render = $hooks['register_block_type_args']($throwing_render, 'core/page-list')['render_callback'];
try {
    $throwing_render([], '', null);
    throw new LogicException('Expected native callback to throw');
} catch (RuntimeException $error) {
    same('fixture render interrupted', $error->getMessage(), 'Native render error is preserved');
}
same(false, isset($hooks['get_pages']), 'Page List restores hook scope after an exception');

$origin = 'https://blackswanbss.com';
same([], offplan_discovery_ids(), 'A separate site never excludes the Real Estate IDs');
same([77], $hooks['aioseo_sitemap_exclude_posts']([77], 'general'), 'Other-site sitemap entries are unchanged');
same($menu, $hooks['wp_nav_menu_objects']($menu), 'Other-site menu remains intact');
echo "Off-plan discovery checks passed ($checks assertions)\n";
