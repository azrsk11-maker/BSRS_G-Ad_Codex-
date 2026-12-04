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
