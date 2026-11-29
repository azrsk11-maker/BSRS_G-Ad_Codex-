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
function add_action($name, $fn) { $GLOBALS['hooks'][$name] = $fn; }
function add_filter($name, $fn, $priority = 10, $accepted = 1) { $GLOBALS['hooks'][$name] = $fn; }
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
same($filtered, $hooks['rest_post_search_query']($initial), 'Public REST search respects the exact exclusions');
same([0], $hooks['rest_post_search_query'](['post__in' => [26751]])['post__in'],
    'A fully excluded explicit include list remains empty');
$editor = true;
same($initial, $hooks['rest_post_search_query']($initial), 'Editor REST search is preserved');
same($filtered, $hooks['wp_sitemaps_posts_query_args']($initial, 'page'), 'Core page sitemap only');
same($initial, $hooks['wp_sitemaps_posts_query_args']($initial, 'post'), 'Core post sitemap is preserved');
same([77, 32000, 26751, 32003], $hooks['aioseo_sitemap_exclude_posts']([77, 32000], 'general'),
    'AIOSEO existing exclusions and exact page IDs coexist');
same([77], $hooks['aioseo_sitemap_exclude_posts']([77], 'video'), 'AIOSEO unrelated sitemap types are preserved');
$origin = 'https://blackswanbss.com';
same([], offplan_discovery_ids(), 'A separate site never excludes the Real Estate IDs');
same([77], $hooks['aioseo_sitemap_exclude_posts']([77], 'general'), 'Other-site sitemap entries are unchanged');
echo "Off-plan discovery checks passed ($checks assertions)\n";
