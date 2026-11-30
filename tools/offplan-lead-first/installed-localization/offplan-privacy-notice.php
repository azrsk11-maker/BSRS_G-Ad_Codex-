<?php
namespace BSRE\Enquiries;
if (!defined('ABSPATH')) exit;

const OFFPLAN_ENGLISH_PRIVACY_PATH = '/property-enquiry-privacy-notice/';
const OFFPLAN_LOCAL_PRIVACY_NOTICES = [
    '/off-plan-dubai-de-de/' => ['de-DE', 'property-enquiry-privacy-notice-de-de',
        'e4d86d313ab44e089e188b36d1f8238eed41a0d67579ada60eb5f6fa4dc75c71'],
    '/off-plan-dubai-fr-fr/' => ['fr-FR', 'property-enquiry-privacy-notice-fr-fr',
        '214d352e7c9ff1333656a7944152e35984f093aea70da616d708d8f05744428a'],
    '/off-plan-dubai-zh-hant-tw/' => ['zh-Hant-TW', 'property-enquiry-privacy-notice-zh-hant-tw',
        '4acd571bef3605996b468f6d90faaeb15f4c5dc959c8a8dc0f3311c2918cc3c6'],
];

/** An operator may bind only the exact approved native page for this dedicated route. */
function offplan_local_privacy_notice(string $path): array {
    $rule = OFFPLAN_LOCAL_PRIVACY_NOTICES[$path] ?? null;
    $ids = defined('BSRE_OFFPLAN_LOCAL_PRIVACY_PAGE_IDS') ? BSRE_OFFPLAN_LOCAL_PRIVACY_PAGE_IDS : [];
    if ($rule === null || !is_array($ids)) return [];
    $id = $ids[$path] ?? 0;
    $english_id = defined('BSRE_PRIVACY_NOTICE_PAGE_ID') ? (int) BSRE_PRIVACY_NOTICE_PAGE_ID : 0;
    if (!is_int($id) || $id < 1 || $id === $english_id || count(array_keys($ids, $id, true)) !== 1) return [];

    [$language, $slug, $expected] = $rule;
    $post = get_post($id);
    if (!$post || $post->post_type !== 'page' || $post->post_status !== 'publish'
        || (int) $post->post_parent !== 0 || $post->post_password !== '' || $post->post_name !== $slug
        || get_page_template_slug($id) !== '' || get_page_uri($id) !== $slug
        || !hash_equals($expected, hash('sha256', $post->post_content))) return [];

    $url = owned_parent_url(get_permalink($id), '/' . $slug . '/');
    return $url === '' ? [] : ['url' => $url, 'language' => $language];
}

function offplan_form_privacy_notice(string $path): array {
    $fallback = isset(OFFPLAN_LOCAL_PRIVACY_NOTICES[$path]) ? OFFPLAN_ENGLISH_PRIVACY_PATH : '';
    return offplan_local_privacy_notice($path) ?: ['url' => owned_parent_url(privacy_url(), $fallback), 'language' => 'en'];
}

function offplan_country_ad_privacy_notice(string $path): array {
    if ($path === '/off-plan-dubai-de-de/') return offplan_local_privacy_notice($path);
    $url = owned_parent_url(privacy_url(), OFFPLAN_ENGLISH_PRIVACY_PATH);
    return $url === '' ? [] : ['url' => $url, 'language' => 'en'];
}
