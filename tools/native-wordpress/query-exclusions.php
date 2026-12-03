<?php
namespace BSRE\NativePlanning\Query;

if (!defined('ABSPATH')) return;

// Separate plugin directories may contain the same shared helper.
if (!function_exists(__NAMESPACE__ . '\\exclude_paid_page_ids')) {
    function exclude_paid_page_ids(array $args, array $ids): array {
        if (!$ids) return $args;
        // WP_Query gives post__in precedence over post__not_in.
        if (!empty($args['post__in'])) {
            $args['post__in'] = array_values(array_diff((array) $args['post__in'], $ids)) ?: [0];
        }
        $args['post__not_in'] = array_values(array_unique(array_merge((array) ($args['post__not_in'] ?? []), $ids)));
        return $args;
    }
}
