<?php
/**
 * Plugin Name: BSRE Off-Plan Discovery
 * Description: Excludes exact off-plan paid-entry pages from public discovery surfaces.
 * Version: 0.1.2
 * Requires PHP: 7.1
 */
namespace BSRE\NativePlanning;

if (!defined('ABSPATH') || !defined('BSRE_OFFPLAN_DISCOVERY_EXCLUSION_ENABLED')
    || BSRE_OFFPLAN_DISCOVERY_EXCLUSION_ENABLED !== true) return;

add_action('plugins_loaded', static function (): void {
    // An existing companion may already have registered the same exclusions.
    if (function_exists(__NAMESPACE__ . '\\offplan_discovery_ids')) return;
    require_once __DIR__ . '/offplan-discovery.php';
}, PHP_INT_MAX);
