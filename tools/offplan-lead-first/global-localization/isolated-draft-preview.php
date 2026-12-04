<?php
namespace BSRE\Enquiries;
if (!defined('ABSPATH')) exit;

/* REVIEW_DRAFT_REGISTRY */

function offplan_global_review_ids(): array {
    if (wp_get_environment_type() !== 'local'
        || !defined('BSRE_OFFPLAN_GLOBAL_DRAFT_PREVIEW_ENABLED') || BSRE_OFFPLAN_GLOBAL_DRAFT_PREVIEW_ENABLED !== true
        || !defined('WP_HTTP_BLOCK_EXTERNAL') || WP_HTTP_BLOCK_EXTERNAL !== true
        || !defined('DISABLE_WP_CRON') || DISABLE_WP_CRON !== true
        || (defined('BSRE_OFFPLAN_COUNTRY_TRANSPORT_ENABLED') && BSRE_OFFPLAN_COUNTRY_TRANSPORT_ENABLED === true)) return [];

    return offplan_country_validate_page_ids(
        get_option('bsre_offplan_global_review_draft_ids_v1', []),
        OFFPLAN_GLOBAL_DRAFT_REVIEW,
        offplan_country_page_ids()
    ) ?? [];
}

function offplan_global_review_scope(int $id): ?array {
    $path = array_search($id, offplan_global_review_ids(), true);
    if (!is_string($path)) return null;

    return ['kind' => 'service', 'slug' => 'off-plan', 'path' => $path,
        'country_alias' => OFFPLAN_GLOBAL_DRAFT_REVIEW[$path]['locale'], 'country_preview_only' => true,
        'global_draft_review' => true];
}

function offplan_global_review_binding(array $scope, array $held): array {
    $path = $scope['path'];
    $id = offplan_global_review_ids()[$path] ?? 0;
    $review = OFFPLAN_GLOBAL_DRAFT_REVIEW[$path] ?? null;
    if (!$id || !$review || $review['locale'] !== $scope['country_alias']
        || !is_page() || !is_preview() || managed_native_page_id(get_queried_object_id()) !== $id
        || !current_user_can('edit_post', $id) || get_post_type($id) !== 'page' || get_post_status($id) !== 'draft'
        || get_page_template_slug($id) !== '' || !in_array(get_post_field('post_parent', $id, 'raw'), [0, '0'], true)
        || get_post_field('post_password', $id, 'raw') !== '' || get_post_field('post_name', $id, 'raw') !== trim($path, '/')
        || get_page_uri($id) !== trim($path, '/') || get_post_meta($id, 'bsre_review_locale', false) !== [$review['locale']]
        || registered_service_page_id('off-plan') !== 26751 || (live_paths()['off-plan'] ?? null) !== '/enquire/off-plan/'
        || hash('sha256', get_post_field('post_title', $id, 'raw')) !== $review['title_sha256']
        || hash('sha256', get_post_field('post_content', $id, 'raw')) !== $review['body_sha256']) return $held;

    return ['mode' => 'preview', 'reason' => '', 'scope' => $scope, 'id' => $id, 'canonical' => ''];
}

function offplan_global_review_variant_files(array $binding): array {
    if ($binding['mode'] !== 'preview') return [];
    $scope = $binding['scope'];
    $path = $scope['path'];
    $review = OFFPLAN_GLOBAL_DRAFT_REVIEW[$path] ?? null;
    if (!$review || !$review['localized'] || $review['locale'] !== $scope['country_alias']
        || (offplan_global_review_ids()[$path] ?? 0) !== $binding['id']) return [];

    $locale = $review['locale'];
    return ['lead.js', 'consent-bridge.js', 'off-plan.' . $locale . '.php', $locale . '.json'];
}

function offplan_global_review_content(string $html, array $binding): ?string {
    $scope = $binding['scope'];
    if ($binding['mode'] !== 'preview' || ($scope['global_draft_review'] ?? false) !== true) return null;
    $review = OFFPLAN_GLOBAL_DRAFT_REVIEW[$scope['path']] ?? null;
    if (!$review || $review['locale'] !== $scope['country_alias']
        || (offplan_global_review_ids()[$scope['path']] ?? 0) !== $binding['id']) return null;

    $source = dirname(__DIR__) . '/templates/global-draft-copy/' . $review['locale'] . '.php';
    $bytes = @file_get_contents($source, false, null, 0, 16385);
    $prefix = OFFPLAN_PROTECTED_SOURCE_PREFIX;
    if (!is_string($bytes) || strlen($bytes) > 16384 || !str_starts_with($bytes, $prefix)
        || hash('sha256', $bytes) !== $review['copy_sha256']) return null;
    $copy = json_decode(substr($bytes, strlen($prefix)), true, 8);
    if (!is_array($copy) || array_keys($copy) !== ['title', 'hero', 'guidance', 'skip']
        || array_filter($copy, fn($part) => !is_string($part) || $part === '')) return null;

    $hero = '<main id="main"><section class="hero" aria-labelledby="hero-title"><div class="hero-copy">';
    $form = '<div class="form-card" id="enquiry">';
    $guidance = '<section class="steps-section" aria-labelledby="steps-title">';
    $end = '</main>';
    foreach ([$hero, $form, $guidance, $end] as $marker) {
        if (substr_count($html, $marker) !== 1) return null;
    }
    $hero_end = strpos($html, $hero) + strlen($hero);
    $form_start = strpos($html, $form);
    $guidance_start = strpos($html, $guidance);
    $main_end = strpos($html, $end);
    if (!($hero_end < $form_start && $form_start < $guidance_start && $guidance_start < $main_end)) return null;

    $composed = substr($html, 0, $hero_end) . $copy['hero'] . '</div>'
        . substr($html, $form_start, $guidance_start - $form_start) . $copy['guidance'] . substr($html, $main_end);
    $composed = preg_replace_callback('~<title>[^<]*</title>~', fn() => '<title>' . esc_html($copy['title']) . '</title>',
        $composed, -1, $titles);
    if ($titles !== 1 || !is_string($composed)) return null;

    $brand = '<a class="brand" href="https://blackswanrealestate.ae/" aria-label="Black Swan Real Estate official website">';
    foreach ([
        '<a class="skip" href="#main">Skip to content</a>' => '<a class="skip" href="#main">' . esc_html($copy['skip']) . '</a>',
        '<main id="main">' => '<main id="main" tabindex="-1">',
        $brand => substr($brand, 0, -1) . ' lang="en" dir="ltr">',
    ] as $current => $replacement) {
        $composed = str_replace($current, $replacement, $composed, $count);
        if ($count !== 1) return null;
    }
    // The server-rendered preview notice is sufficient with or without JavaScript.
    foreach ([
        '~<div class="header-actions">.*?</div>~s' => '',
        '~<footer class="footer">.*?</footer>~s' => '<footer class="footer"><p lang="en" dir="ltr">Black Swan Real Estate</p></footer>',
        '~<div class="sticky-call">.*?</div>~s' => '',
        '~<noscript><p class="noscript">.*?</p></noscript>~s' => '',
    ] as $pattern => $replacement) {
        $composed = preg_replace($pattern, $replacement, $composed, -1, $count);
        if ($count !== 1 || !is_string($composed)) return null;
    }
    return $composed;
}
