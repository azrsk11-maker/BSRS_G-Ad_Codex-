<?php
declare(strict_types=1);
namespace BSRE\Enquiries;

define('ABSPATH', __DIR__);
define('BSRE_OFFPLAN_GLOBAL_DRAFT_PREVIEW_ENABLED', true);
define('WP_HTTP_BLOCK_EXTERNAL', true);
define('DISABLE_WP_CRON', true);
define(__NAMESPACE__ . '\\OFFPLAN_GLOBAL_DRAFT_REVIEW', [
    '/off-plan-dubai-fil-ph/' => [
        'locale' => 'fil-PH', 'localized' => true,
        'title_sha256' => hash('sha256', 'Synthetic draft title'),
        'body_sha256' => hash('sha256', '<p>Synthetic body</p>'),
    ],
]);

const PATH = '/off-plan-dubai-fil-ph/';
const HELD = ['mode' => 'held'];
$fixture = [
    'environment' => 'local', 'preview' => true, 'can_edit' => true, 'id' => 41001, 'status' => 'draft',
    'locale_meta' => ['fil-PH'], 'slug' => 'off-plan-dubai-fil-ph',
    'post_title' => 'Synthetic draft title', 'post_content' => '<p>Synthetic body</p>',
];
function wp_get_environment_type() { return $GLOBALS['fixture']['environment']; }
function get_option($key, $default) { return $key === 'bsre_offplan_global_review_draft_ids_v1' ? [PATH => 41001] : $default; }
function offplan_country_page_ids() { return []; }
function offplan_country_validate_page_ids($ids, $scope, $existing) { return array_intersect_key($ids, $scope); }
function is_page() { return true; }
function is_preview() { return $GLOBALS['fixture']['preview']; }
function managed_native_page_id($id) { return $id; }
function get_queried_object_id() { return $GLOBALS['fixture']['id']; }
function current_user_can($permission, $id) { return $permission === 'edit_post' && $id === 41001 && $GLOBALS['fixture']['can_edit']; }
function get_post_type($id) { return 'page'; }
function get_post_status($id) { return $GLOBALS['fixture']['status']; }
function get_page_template_slug($id) { return ''; }
function get_page_uri($id) { return $GLOBALS['fixture']['slug']; }
function get_post_field($field, $id, $filter) {
    return match ($field) {
        'post_parent' => 0, 'post_password' => '', 'post_name' => $GLOBALS['fixture']['slug'],
        default => $GLOBALS['fixture'][$field],
    };
}
function get_post_meta($id, $key, $single) { return $key === 'bsre_review_locale' && !$single ? $GLOBALS['fixture']['locale_meta'] : null; }
function registered_service_page_id($slug) { return $slug === 'off-plan' ? 26751 : 0; }
function live_paths() { return ['off-plan' => '/enquire/off-plan/']; }

require __DIR__ . '/isolated-draft-preview.php';

$checks = 0;
function verify($condition, $label): void {
    if (!$condition) throw new \RuntimeException($label);
    ++$GLOBALS['checks'];
}
$baseline = $fixture;
$scope = offplan_global_review_scope(41001);
verify($scope !== null && $scope['country_alias'] === 'fil-PH' && $scope['country_preview_only'] === true, 'Exact draft scope');
$binding = offplan_global_review_binding($scope, HELD);
verify($binding['mode'] === 'preview', 'Exact editor draft');
verify(offplan_global_review_variant_files($binding) === ['lead.js', 'consent-bridge.js', 'off-plan.fil-PH.php', 'fil-PH.json'], 'Exact variant');
verify(offplan_global_review_variant_files(['mode' => 'live'] + $binding) === [], 'Live binding is refused');
verify(offplan_global_review_scope(41002) === null, 'Unbound ID');
foreach ([
    'environment' => 'production', 'preview' => false, 'can_edit' => false, 'id' => 41002,
    'status' => 'publish', 'locale_meta' => ['fil-PH', 'fil-PH'], 'slug' => 'different-slug',
    'post_title' => 'Changed title', 'post_content' => '<p>Changed body</p>',
] as $field => $wrong) {
    $fixture = [$field => $wrong] + $baseline;
    verify(offplan_global_review_binding($scope, HELD) === HELD, "Denied {$field}");
}
$fixture = $baseline;
verify(offplan_global_review_binding(['country_alias' => 'en-PH'] + $scope, HELD) === HELD, 'Forged locale');
echo "{$checks} isolated draft binding checks passed\n";
