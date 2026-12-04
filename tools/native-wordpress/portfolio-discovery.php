<?php
/** Explicit WordPress visibility binding for reviewed native portfolio pages. */
namespace BSRE\NativePlanning\Portfolio;

if (!defined('ABSPATH')) return;

require_once __DIR__ . '/query-exclusions.php';

use BSRE\NativePlanning\Query;

const ORIGIN = 'https://blackswanrealestate.ae';
const SCHEMA = 'bsre-native-page-plan-v1';

function public_view(): bool {
    return !is_admin() && !(defined('REST_REQUEST') && REST_REQUEST && current_user_can('edit_pages'));
}

function bound_pages(array $plan, array $bindings): array {
    $planned = $plan['pages'] ?? null;
    if (($plan['schema'] ?? null) !== SCHEMA || ($plan['mode'] ?? null) !== 'PLAN_ONLY'
        || ($plan['site_origin_expected'] ?? null) !== ORIGIN
        || !is_array($planned) || !array_is_list($planned) || count($planned) !== 360
        || count($bindings) > 360) return [];
    $used = [];
    foreach ($bindings as $id) {
        if (!is_int($id) || $id < 1 || isset($used[$id])) return [];
        $used[$id] = true;
    }
    $paths = [];
    foreach ($planned as $page) {
        $key = $page['campaign_key'] ?? '';
        if (!is_string($key) || !isset($bindings[$key]) || !preg_match('/^BSRE-C([0-9]{4})$/D', $key, $parts)) continue;
        $slot = (int) $parts[1];
        if ($slot < 1 || $slot > 360) continue;
        $landing = 'BSRE-LP' . $parts[1];
        $path = 'lp/' . strtolower($key);
        $id = $bindings[$key];
        if (($page['landing_page_id'] ?? null) !== $landing || ($page['proposed_path'] ?? null) !== '/' . $path . '/'
            || get_post_type($id) !== 'page' || get_post_status($id) !== 'publish' || get_page_uri($id) !== $path
            || get_post_meta($id, '_bsre_campaign_key', false) !== [$key]
            || get_post_meta($id, '_bsre_landing_page_id', false) !== [$landing]
            || get_post_meta($id, '_bsre_native_manifest_schema', false) !== [SCHEMA]) continue;
        $paths[$id] = '/' . $path;
    }
    ksort($paths, SORT_NUMERIC);
    return $paths;
}

function local_path(string $url): ?string {
    $parts = wp_parse_url($url);
    if (!is_array($parts) || isset($parts['user']) || isset($parts['pass'])) return null;
    if (isset($parts['host'])) {
        if (strtolower($parts['host']) !== 'blackswanrealestate.ae'
            || strtolower($parts['scheme'] ?? 'https') !== 'https'
            || (isset($parts['port']) && $parts['port'] !== 443)) return null;
    } elseif (isset($parts['scheme']) || !str_starts_with($url, '/')) {
        return null;
    }
    return rtrim($parts['path'] ?? '', '/');
}

function remove_menu_items(array $items, array $pages): array {
    $paths = array_fill_keys($pages, true);
    $removed = [];
    foreach ($items as $item) {
        if (($item->type === 'post_type' && $item->object === 'page' && isset($pages[(int) $item->object_id]))
            || isset($paths[local_path((string) $item->url) ?? ''])) {
            $removed[(int) $item->ID] = (int) $item->menu_item_parent;
        }
    }
    if (!$removed) return $items;
    $visible = [];
    $parents = [];
    foreach ($items as $item) {
        if (isset($removed[(int) $item->ID])) continue;
        $parent = (int) $item->menu_item_parent;
        $visited = [];
        while (isset($removed[$parent]) && !isset($visited[$parent])) {
            $visited[$parent] = true;
            $parent = $removed[$parent];
        }
        $item = clone $item;
        $item->menu_item_parent = (string) (isset($visited[$parent]) ? 0 : $parent);
        $parents[(int) $item->menu_item_parent] = true;
        $visible[] = $item;
    }
    foreach ($visible as $item) {
        $item->classes = array_values(array_diff($item->classes, ['menu-item-has-children']));
        if (isset($parents[(int) $item->ID])) $item->classes[] = 'menu-item-has-children';
    }
    return $visible;
}

function navigation_blocks(iterable $blocks, array $pages, array $paths): \WP_Block_List {
    $visible = [];
    foreach ($blocks as $block) {
        $hidden = in_array($block->name, ['core/navigation-link', 'core/navigation-submenu'], true)
            && ((($block->attributes['type'] ?? '') === 'page' && isset($pages[(int) ($block->attributes['id'] ?? 0)]))
                || isset($paths[local_path((string) ($block->attributes['url'] ?? '')) ?? '']));
        if ($block->name === 'core/navigation-submenu') {
            $children = navigation_blocks($block->inner_blocks, $pages, $paths);
            if ($hidden) {
                foreach ($children as $child) $visible[] = $child;
                continue;
            }
            $block = clone $block;
            $block->inner_blocks = $children;
            $block->inner_content = array_fill(0, count($children), null);
        }
        if (!$hidden) $visible[] = $block;
    }
    return new \WP_Block_List($visible);
}

function page_list(array $posts, array $pages, int $root): array {
    $parents = [];
    foreach ($posts as $post) $parents[$post->ID] = (int) $post->post_parent;
    $visible = [];
    foreach ($posts as $post) {
        if (isset($pages[$post->ID])) continue;
        $parent = $parents[$post->ID];
        $seen = [$post->ID => true];
        while ($parent !== $root && isset($pages[$parent])) {
            if (isset($seen[$parent])) {
                $parent = $root;
                break;
            }
            $seen[$parent] = true;
            $parent = $parents[$parent] ?? $root;
        }
        if ($parent !== $parents[$post->ID]) {
            $restored_parent = clone $post;
            $restored_parent->ancestors = $post->ancestors;
            $restored_parent->post_parent = $parent;
            $visible[] = $restored_parent;
            continue;
        }
        $visible[] = $post;
    }
    return $visible;
}

function register(array $plan, array $bindings): array {
    if (!defined('BSRE_PORTFOLIO_DISCOVERY_ENABLED') || BSRE_PORTFOLIO_DISCOVERY_ENABLED !== true
        || is_multisite() || rtrim(home_url('/'), '/') !== ORIGIN) return [];
    $pages = bound_pages($plan, $bindings);
    if (!$pages) return [];
    $ids = array_keys($pages);
    $exclude = static fn(array $args): array => Query\exclude_paid_page_ids($args, $ids);
    add_filter('wp_robots', static function (array $robots) use ($pages): array {
        if (is_page() && isset($pages[get_queried_object_id()])) {
            unset($robots['index']);
            $robots['noindex'] = true;
        }
        return $robots;
    });
    add_action('pre_get_posts', static function (\WP_Query $query) use ($exclude): void {
        if (is_admin() || !$query->is_main_query()
            || (!$query->is_search() && !($query->is_feed() && !$query->is_singular()))) return;
        foreach ($exclude(['post__in' => $query->get('post__in'), 'post__not_in' => $query->get('post__not_in')])
            as $key => $value) $query->set($key, $value);
    });
    $rest = static fn(array $args): array => current_user_can('edit_pages') ? $args : $exclude($args);
    add_filter('rest_post_search_query', $rest);
    add_filter('rest_page_query', $rest);
    add_filter('wp_sitemaps_posts_query_args',
        static fn(array $args, string $type): array => $type === 'page' ? $exclude($args) : $args, 10, 2);
    add_filter('aioseo_sitemap_exclude_posts', static fn(array $excluded, string $type): array =>
        $type === 'general' ? array_values(array_unique(array_merge($excluded, $ids))) : $excluded, 10, 2);
    add_filter('wp_list_pages_excludes', static fn(array $excluded): array =>
        public_view() ? array_values(array_unique(array_merge($excluded, $ids))) : $excluded);
    add_filter('wp_nav_menu_objects',
        static fn(array $items): array => public_view() ? remove_menu_items($items, $pages) : $items);
    $paths = array_fill_keys($pages, true);
    add_filter('block_core_navigation_render_inner_blocks', static fn(iterable $blocks): iterable =>
        public_view() ? navigation_blocks($blocks, $pages, $paths) : $blocks);
    $list = \WP_Block_Type_Registry::get_instance()->get_registered('core/page-list');
    if ($list && is_callable($list->render_callback)) {
        $render = $list->render_callback;
        $list->render_callback = static function ($attributes, $content, $block) use ($render, $pages) {
            if (!public_view()) return $render($attributes, $content, $block);
            $root = (int) ($attributes['parentPageID'] ?? 0);
            $filter = static fn(array $posts): array => page_list($posts, $pages, $root);
            add_filter('get_pages', $filter);
            try {
                return $render($attributes, $content, $block);
            } finally {
                remove_filter('get_pages', $filter);
            }
        };
    }
    return $ids;
}
