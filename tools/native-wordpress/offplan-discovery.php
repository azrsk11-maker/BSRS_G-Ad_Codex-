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

function offplan_public_navigation(): bool {
    return !is_admin() && !(defined('REST_REQUEST') && REST_REQUEST && current_user_can('edit_pages'));
}

function offplan_navigation_paths(array $ids): array {
    $paths = [];
    foreach ($ids as $id) $paths['/' . get_page_uri($id)] = true;
    return $paths;
}

function offplan_navigation_url_matches(string $url, array $paths): bool {
    $parts = wp_parse_url($url);
    if (!is_array($parts) || isset($parts['user']) || isset($parts['pass'])) return false;
    if (isset($parts['host'])) {
        if (strtolower($parts['host']) !== 'blackswanrealestate.ae'
            || strtolower($parts['scheme'] ?? 'https') !== 'https'
            || (isset($parts['port']) && $parts['port'] !== 443)) return false;
    } elseif (isset($parts['scheme']) || strpos($url, '/') !== 0) {
        return false;
    }
    return isset($paths[rtrim($parts['path'] ?? '', '/')]);
}

function offplan_navigation_objects(array $nodes, array $removed, string $parent_field, int $root = 0): array {
    if (!$removed) return $nodes;
    $parents = [];
    foreach ($nodes as $node) $parents[(int) $node->ID] = (int) $node->$parent_field;
    foreach ($nodes as $key => $node) {
        $id = (int) $node->ID;
        if (isset($removed[$id])) {
            unset($nodes[$key]);
            continue;
        }
        $parent = $parents[$id];
        $seen = [$id => true];
        while ($parent !== $root && isset($removed[$parent])) {
            if (isset($seen[$parent])) {
                $parent = $root;
                break;
            }
            $seen[$parent] = true;
            $parent = $parents[$parent] ?? $root;
        }
        if ($parent === $parents[$id]) continue;
        $visible = clone $node;
        if ($parent_field === 'post_parent') {
            // A render-only hierarchy change must preserve the public child URL.
            $visible->ancestors = $node->ancestors;
        }
        $visible->$parent_field = $parent;
        $nodes[$key] = $visible;
    }
    return $nodes;
}

add_filter('wp_list_pages_excludes', static function (array $excluded): array {
    return offplan_public_navigation()
        ? array_values(array_unique(array_merge($excluded, offplan_discovery_ids())))
        : $excluded;
});

add_filter('wp_nav_menu_objects', static function (array $items): array {
    if (!offplan_public_navigation()) return $items;
    $ids = offplan_discovery_ids();
    if (!$ids) return $items;
    $paths = offplan_navigation_paths($ids);
    $removed = [];
    $original_parents = [];
    foreach ($items as $item) {
        $original_parents[(int) $item->menu_item_parent] = true;
        $bound_page = $item->type === 'post_type' && $item->object === 'page'
            && in_array((int) $item->object_id, $ids, true);
        if ($bound_page || offplan_navigation_url_matches((string) $item->url, $paths)) {
            $removed[(int) $item->ID] = true;
        }
    }
    if (!$removed) return $items;
    $visible = offplan_navigation_objects($items, $removed, 'menu_item_parent');
    $retained_parents = [];
    foreach ($visible as $item) $retained_parents[(int) $item->menu_item_parent] = true;
    foreach ($visible as $key => $item) {
        $id = (int) $item->ID;
        if (isset($original_parents[$id]) === isset($retained_parents[$id])) continue;
        $item = clone $item;
        $item->classes = array_values(array_diff($item->classes, ['menu-item-has-children']));
        if (isset($retained_parents[$id])) $item->classes[] = 'menu-item-has-children';
        $visible[$key] = $item;
    }
    return $visible;
});

add_filter('register_block_type_args', static function (array $args, string $name): array {
    if ($name !== 'core/page-list' || !is_callable($args['render_callback'] ?? null)) return $args;
    $render = $args['render_callback'];
    $args['render_callback'] = static function ($attributes, $content, $block) use ($render) {
        $ids = offplan_public_navigation() ? offplan_discovery_ids() : [];
        if (!$ids) return $render($attributes, $content, $block);
        $root = (int) ($attributes['parentPageID'] ?? 0);
        $filter = static function (array $pages) use ($ids, $root): array {
            return offplan_navigation_objects($pages, array_fill_keys($ids, true), 'post_parent', $root);
        };
        add_filter('get_pages', $filter);
        try {
            return $render($attributes, $content, $block);
        } finally {
            remove_filter('get_pages', $filter);
        }
    };
    return $args;
}, 10, 2);

function offplan_navigation_blocks(iterable $blocks, array $ids, array $paths): \WP_Block_List {
    $visible = [];
    foreach ($blocks as $block) {
        $attributes = $block->attributes;
        if ($block->name !== 'core/navigation-link' && $block->name !== 'core/navigation-submenu') {
            $visible[] = $block;
            continue;
        }
        $bound_page = ($attributes['type'] ?? '') === 'page'
            && in_array((int) ($attributes['id'] ?? 0), $ids, true);
        $hidden = $bound_page || offplan_navigation_url_matches((string) ($attributes['url'] ?? ''), $paths);
        if ($block->name === 'core/navigation-submenu') {
            $children = offplan_navigation_blocks($block->inner_blocks, $ids, $paths);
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

add_filter('block_core_navigation_render_inner_blocks', static function (iterable $blocks): iterable {
    $ids = offplan_public_navigation() ? offplan_discovery_ids() : [];
    return $ids ? offplan_navigation_blocks($blocks, $ids, offplan_navigation_paths($ids)) : $blocks;
});

add_action('pre_get_posts', static function (\WP_Query $query): void {
    if (is_admin() || !$query->is_main_query()
        || (!$query->is_search() && !($query->is_feed() && !$query->is_singular()))) return;
    $args = Query\exclude_paid_page_ids(['post__in' => $query->get('post__in'), 'post__not_in' => $query->get('post__not_in')],
        offplan_discovery_ids());
    foreach ($args as $key => $value) $query->set($key, $value);
});

$exclude_rest_collections = static function (array $args): array {
    return current_user_can('edit_pages') ? $args : Query\exclude_paid_page_ids($args, offplan_discovery_ids());
};
add_filter('rest_post_search_query', $exclude_rest_collections);
add_filter('rest_page_query', $exclude_rest_collections);

add_filter('wp_sitemaps_posts_query_args', static function (array $args, string $post_type): array {
    return $post_type === 'page' ? Query\exclude_paid_page_ids($args, offplan_discovery_ids()) : $args;
}, 10, 2);

add_filter('aioseo_sitemap_exclude_posts', static function (array $ids, string $type): array {
    // AIOSEO's RSS sitemap uses the general sitemap's post exclusion list.
    return $type === 'general' ? array_values(array_unique(array_merge($ids, offplan_discovery_ids()))) : $ids;
}, 10, 2);
