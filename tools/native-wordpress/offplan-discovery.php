<?php
/** Opt-in review companion for the native off-plan paid entry pages. */
namespace BSRE\NativePlanning;

if (!defined('ABSPATH') || !defined('BSRE_OFFPLAN_DISCOVERY_EXCLUSION_ENABLED')
    || BSRE_OFFPLAN_DISCOVERY_EXCLUSION_ENABLED !== true) return;

require_once __DIR__ . '/query-exclusions.php';

function offplan_discovery_ids(): array {
    if (rtrim(home_url('/'), '/') !== 'https://blackswanrealestate.ae') return [];
    $bound = ['enquire/off-plan' => 26751, 'off-plan-dubai-en-in' => 26865];
    $options = [
        'bsre_offplan_country_page_ids_v1' => ['en-de', 'de-de', 'en-fr', 'fr-fr', 'en-tw', 'zh-hant-tw'],
        'bsre_offplan_regional_intake_page_ids_v1' => ['ar-ae', 'hi-in'],
    ];
    foreach ($options as $name => $locales) {
        $mapping = get_option($name, []);
        if (!is_array($mapping)) continue;
        foreach ($locales as $locale) {
            $slug = 'off-plan-dubai-' . $locale;
            $value = $mapping['/' . $slug . '/'] ?? null;
            if (!is_int($value) && !is_string($value)) continue;
            $id = filter_var($value, FILTER_VALIDATE_INT, ['options' => ['min_range' => 1]]);
            if ($id && !in_array($id, [26750, 26751, 26752, 26753, 26754, 26755, 26865], true)) {
                $bound[$slug] = $id;
            }
        }
    }
    $ids = [];
    foreach ($bound as $path => $id) {
        if (get_post_type($id) === 'page' && get_post_status($id) === 'publish' && get_page_uri($id) === $path) {
            $ids[] = $id;
        }
    }
    return $ids;
}

add_action('pre_get_posts', static function (\WP_Query $query): void {
    if (is_admin() || !$query->is_main_query()
        || (!$query->is_search() && !($query->is_feed() && !$query->is_singular()))) return;
    $args = Query\exclude_paid_page_ids(['post__in' => $query->get('post__in'), 'post__not_in' => $query->get('post__not_in')],
        offplan_discovery_ids());
    foreach ($args as $key => $value) $query->set($key, $value);
});

add_filter('rest_post_search_query', static function (array $args): array {
    return current_user_can('edit_pages') ? $args : Query\exclude_paid_page_ids($args, offplan_discovery_ids());
});

add_filter('wp_sitemaps_posts_query_args', static function (array $args, string $post_type): array {
    return $post_type === 'page' ? Query\exclude_paid_page_ids($args, offplan_discovery_ids()) : $args;
}, 10, 2);

add_filter('aioseo_sitemap_exclude_posts', static function (array $ids, string $type): array {
    // AIOSEO's RSS sitemap uses the general sitemap's post exclusion list.
    return $type === 'general' ? array_values(array_unique(array_merge($ids, offplan_discovery_ids()))) : $ids;
}, 10, 2);
