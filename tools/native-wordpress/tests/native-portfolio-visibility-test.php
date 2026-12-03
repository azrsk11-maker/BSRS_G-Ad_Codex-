<?php
/** Exercise visibility on the disposable fixture after the draft-only scale checks. */
declare(strict_types=1);

use BSRE\NativeDraftLab as Writer;
use BSRE\NativePlanning\Portfolio;

(static function () use ($saved, $source, $parentId, $ordinaryId, $ordinaryBefore, $reviewed): void {
    global $wp_rewrite;

    portfolio_check(PHP_SAPI === 'cli' && ABSPATH === '/opt/wordpress/' && DB_NAME === 'bsre_synthetic'
        && DB_HOST === 'localhost:/tmp/bsre.sock' && WP_HOME === 'http://bsre.invalid'
        && WP_HTTP_BLOCK_EXTERNAL === true && !is_multisite() && count($saved) === 360,
        'visibility uses the existing isolated portfolio fixture');

    require_once $reviewed . '/portfolio-discovery.php';

    update_option('blog_public', 1);
    $wp_rewrite->set_permalink_structure('/%postname%/');

    portfolio_check(wp_update_post(['ID' => $parentId, 'post_name' => 'lp', 'post_status' => 'publish'], true)
        === $parentId && get_page_uri($parentId) === 'lp', 'native /lp fixture parent');

    $plannedByCampaign = array_column($source['pages'], null, 'campaign_key');
    $bindings = [];
    foreach ($saved as $id => $entry) {
        $campaign = $entry['page']['campaign_key'];
        $bindings[$campaign] = $id;
        $updated = wp_update_post(['ID' => $id, 'post_status' => 'publish', 'meta_input' => [
            '_bsre_native_manifest_schema' => $source['schema'],
        ]], true);
        portfolio_check($updated === $id && get_post_status($id) === 'publish'
            && '/' . get_page_uri($id) . '/' === $plannedByCampaign[$campaign]['proposed_path'],
            'synthetic publication preserves the exact planned native route for ' . $campaign);
    }

    $lookalikeId = wp_insert_post(['post_type' => 'page', 'post_status' => 'publish', 'post_parent' => $parentId,
        'post_name' => 'bsre-c0361', 'post_title' => 'Synthetic ordinary portfolio lookalike', 'meta_input' => [
            '_bsre_native_manifest_schema' => $source['schema'],
            '_bsre_campaign_key' => 'BSRE-C0361',
            '_bsre_landing_page_id' => 'BSRE-LP0361',
        ]], true);
    portfolio_check(is_int($lookalikeId) && get_page_uri($lookalikeId) === 'lp/bsre-c0361',
        'ordinary page sharing the portfolio parent, markers and slug pattern');

    $firstCampaign = array_key_first($bindings);
    $firstId = $bindings[$firstCampaign];
    $firstPath = trim($source['pages'][0]['proposed_path'], '/');
    $childId = wp_insert_post(['post_type' => 'page', 'post_status' => 'publish', 'post_parent' => $firstId,
        'post_name' => 'ordinary-child', 'post_title' => 'Synthetic ordinary nested page'], true);
    portfolio_check(is_int($childId) && get_page_uri($childId) === $firstPath . '/ordinary-child',
        'ordinary child retains the full native path of its bound parent');

    $menuId = wp_create_nav_menu('Synthetic portfolio visibility');
    portfolio_check(is_int($menuId) && $menuId > 0, 'native classic navigation menu');
    $parentItem = wp_update_nav_menu_item($menuId, 0, ['menu-item-type' => 'post_type',
        'menu-item-object' => 'page', 'menu-item-object-id' => $firstId, 'menu-item-status' => 'publish']);
    portfolio_check(is_int($parentItem) && $parentItem > 0, 'native classic bound parent menu item');
    $childItem = wp_update_nav_menu_item($menuId, 0, ['menu-item-type' => 'post_type',
        'menu-item-object' => 'page', 'menu-item-object-id' => $childId, 'menu-item-parent-id' => $parentItem,
        'menu-item-status' => 'publish']);
    portfolio_check(is_int($childItem) && $childItem > 0, 'native classic ordinary nested menu item');

    $editorId = get_current_user_id();
    wp_set_current_user(0);

    $query = static function (array $args): WP_Query {
        global $wp_query, $wp_the_query;
        $wp_query = $wp_the_query = new WP_Query();
        $wp_query->query($args);
        return $wp_query;
    };
    $robots = static function (): string {
        ob_start();
        wp_robots();
        return (string) ob_get_clean();
    };
    $navigationLinks = static function (string $markup): array {
        $links = [];
        $tags = new WP_HTML_Tag_Processor($markup);
        while ($tags->next_tag('a')) {
            $href = $tags->get_attribute('href');
            if (is_string($href)) $links[] = $href;
        }
        return $links;
    };
    $restIds = static function (string $route, array $args): array {
        $request = new WP_REST_Request('GET', $route);
        $request->set_query_params($args);
        $response = rest_do_request($request);
        portfolio_check($response->get_status() === 200 && is_array($response->get_data()), 'REST collection ' . $route);
        return array_column($response->get_data(), 'id');
    };

    $siteHome = static function (string $url): string {
        return preg_replace('~^http://bsre\.invalid(?=/|$)~', 'https://blackswanrealestate.ae', $url);
    };
    add_filter('home_url', $siteHome);
    portfolio_check(Portfolio\register($source, $bindings) === [], 'portfolio discovery defaults to disabled');
    remove_filter('home_url', $siteHome);
    define('BSRE_PORTFOLIO_DISCOVERY_ENABLED', true);
    portfolio_check(Portfolio\register($source, $bindings) === [], 'different site origin stays excluded from scope');

    add_filter('home_url', $siteHome);
    portfolio_check(Portfolio\register($source, [$firstCampaign => $lookalikeId]) === [],
        'a crossed mapping cannot bind an ordinary portfolio lookalike');
    add_post_meta($firstId, '_bsre_native_manifest_schema', 'extra marker');
    portfolio_check(Portfolio\register($source, [$firstCampaign => $firstId]) === [],
        'a competing manifest marker prevents the native identity from binding');
    delete_post_meta($firstId, '_bsre_native_manifest_schema', 'extra marker');
    $query(['page_id' => $ordinaryId]);
    $ordinaryRobots = $robots();
    $query(['pagename' => $firstPath]);
    portfolio_check(!str_contains($ordinaryRobots, 'noindex') && !str_contains($robots(), 'noindex'),
        'public WordPress baseline exposes no global noindex');

    $search = ['s' => 'Synthetic', 'post_type' => 'page', 'posts_per_page' => -1, 'fields' => 'ids'];
    $paidIds = array_values($bindings);
    sort($paidIds, SORT_NUMERIC);
    $controls = [$ordinaryId, $lookalikeId, $childId];
    $searchBefore = $query($search)->posts;
    $sitemaps = new WP_Sitemaps_Posts();
    $sitemapBefore = array_column($sitemaps->get_url_list(1, 'page'), 'loc');
    $paidLinks = array_map('get_permalink', $paidIds);
    $controlLinks = array_map('get_permalink', $controls);
    portfolio_check(!array_diff(array_merge($paidIds, $controls), $searchBefore)
        && !array_diff(array_merge($paidLinks, $controlLinks), $sitemapBefore),
        'all 360 pages are eligible in native discovery before registration');
    portfolio_check($restIds('/wp/v2/pages', ['include' => [$firstId]]) === [$firstId],
        'paid control can appear in the unfiltered native REST collection');

    portfolio_check(Portfolio\register($source, $bindings) === $paidIds, 'all 360 exact native IDs bind');

    foreach ($bindings as $campaign => $id) {
        $path = $plannedByCampaign[$campaign]['proposed_path'];
        $direct = $query(['pagename' => trim($path, '/')]);
        portfolio_check($direct->is_page($id) && $direct->get_queried_object_id() === $id
            && wp_parse_url(wp_get_canonical_url($id), PHP_URL_PATH) === $path
            && preg_match('/\bnoindex\b/', $robots()) === 1,
            'direct route, canonical and rendered noindex for ' . $campaign);
    }

    foreach ($controls as $id) {
        portfolio_check($query(['page_id' => $id])->is_page($id) && $robots() === $ordinaryRobots,
            'ordinary direct page and robots directives preserved');
    }

    $searchAfter = $query($search)->posts;
    portfolio_check(!array_intersect($paidIds, $searchAfter) && !array_diff($controls, $searchAfter),
        'anonymous native main search');
    portfolio_check($query($search + ['post__in' => [$firstId]])->posts === [],
        'native search cannot restore a bound ID through a sole inclusion');

    $sitemapAfter = array_column($sitemaps->get_url_list(1, 'page'), 'loc');
    portfolio_check(!array_intersect($paidLinks, $sitemapAfter) && !array_diff($controlLinks, $sitemapAfter),
        'core page sitemap excludes bound URLs and retains both ordinary URLs');
    $aioseoExclusions = apply_filters('aioseo_sitemap_exclude_posts', [$lookalikeId], 'general');
    portfolio_check(!array_diff(array_merge([$lookalikeId], $paidIds), $aioseoExclusions)
        && !in_array($ordinaryId, $aioseoExclusions, true)
        && apply_filters('aioseo_sitemap_exclude_posts', [$lookalikeId], 'other') === [$lookalikeId],
        'SEO sitemap hook merges only the existing general exclusions and exact paid IDs');

    $feed = $query(['feed' => 'rss2', 'post_type' => 'page', 'post__in' => [$firstId, $ordinaryId],
        'posts_per_rss' => 10, 'fields' => 'ids']);
    portfolio_check($feed->is_feed() && !$feed->is_singular() && $feed->posts === [$ordinaryId],
        'native collection feed removes the bound ID and retains an ordinary page');

    $pages = $restIds('/wp/v2/pages', ['per_page' => 100, 'search' => 'Synthetic']);
    $results = $restIds('/wp/v2/search', ['per_page' => 100, 'search' => 'Synthetic', 'subtype' => ['page']]);
    portfolio_check(!array_intersect($paidIds, $pages) && !array_diff($controls, $pages)
        && !array_intersect($paidIds, $results) && !array_diff($controls, $results),
        'anonymous REST pages and search collections retain ordinary results');
    portfolio_check($restIds('/wp/v2/pages', ['include' => [$firstId]]) === []
        && $restIds('/wp/v2/pages', ['include' => [$firstId, $ordinaryId]]) === [$ordinaryId],
        'REST page inclusion cannot restore a bound ID or remove an ordinary ID');
    $single = rest_do_request(new WP_REST_Request('GET', '/wp/v2/pages/' . $firstId));
    portfolio_check($single->get_status() === 200 && ($single->get_data()['id'] ?? null) === $firstId,
        'one known direct REST page remains addressable');

    $classic = $navigationLinks((string) wp_list_pages(['echo' => 0, 'title_li' => '']));
    $block = $navigationLinks(do_blocks('<!-- wp:page-list /-->'));
    foreach ([$classic, $block] as $links) {
        portfolio_check(!array_intersect($paidLinks, $links) && !array_diff($controlLinks, $links),
            'classic and block automatic page lists preserve ordinary links');
    }

    $curated = $navigationLinks((string) wp_nav_menu(['menu' => $menuId, 'fallback_cb' => false, 'echo' => false]));
    $menuItems = wp_get_nav_menu_items($menuId);
    $nativeParents = array_column($menuItems, 'menu_item_parent', 'ID');
    portfolio_check($curated === [get_permalink($childId)] && isset($nativeParents[$parentItem])
        && (int) ($nativeParents[$childItem] ?? 0) === $parentItem,
        'classic curated menu promotes the ordinary link and preserves the saved hierarchy');

    $blockOpen = static fn(string $name, array $attributes, bool $single = false): string =>
        '<!-- wp:' . $name . ' ' . wp_json_encode($attributes) . ($single ? ' /-->' : ' -->');
    $externalLink = 'https://example.invalid/' . $firstPath;
    $customLocal = '/' . $firstPath;
    $menu = $blockOpen('navigation', ['overlayMenu' => 'never'])
        . $blockOpen('navigation-submenu', ['label' => 'Synthetic paid parent', 'type' => 'page',
            'kind' => 'post-type', 'id' => $firstId, 'url' => get_permalink($firstId)])
        . $blockOpen('navigation-link', ['label' => 'Synthetic ordinary child', 'type' => 'page',
            'kind' => 'post-type', 'id' => $childId, 'url' => get_permalink($childId)], true)
        . '<!-- /wp:navigation-submenu -->'
        . $blockOpen('navigation-link', ['label' => 'Synthetic same-site paid link', 'url' => $customLocal], true)
        . $blockOpen('navigation-link', ['label' => 'Synthetic external control', 'url' => $externalLink], true)
        . '<!-- /wp:navigation -->';
    $curatedBlocks = $navigationLinks(do_blocks($menu));
    portfolio_check(in_array(get_permalink($childId), $curatedBlocks, true)
        && in_array($externalLink, $curatedBlocks, true)
        && !in_array(get_permalink($firstId), $curatedBlocks, true)
        && !in_array($customLocal, $curatedBlocks, true),
        'curated block menus hide exact paid links and retain ordinary nested and external links');

    wp_set_current_user($editorId);
    portfolio_check($restIds('/wp/v2/pages', ['include' => [$firstId]]) === [$firstId],
        'authenticated editor page collection remains available');
    portfolio_check(Writer\snapshot($ordinaryId) === $ordinaryBefore, 'ordinary control remains byte-identical');
    remove_filter('home_url', $siteHome);

    echo wp_json_encode(['portfolio_visibility_ids' => count($paidIds), 'direct_routes_with_noindex' => count($paidIds),
        'native_search_sitemap_rest_and_page_lists' => 'verified', 'native_feed_and_curated_block_menu' => 'verified',
        'synthetic_published_children' => count($paidIds)]) . "\n";
})();
