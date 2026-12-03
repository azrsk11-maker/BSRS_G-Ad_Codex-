import {createHash} from 'node:crypto';

export const REGIONAL_RECEIPT_PARENT_SHA256 = '263752bf8a79e8c317a9af3a8cb5b1dd4c70480225e8c3619143ef6ce4b4a3a2';
export const REGIONAL_RECEIPT_PRESENTATION_SHA256 = '8c1e03f99c1719ecf2e5c214d41ccef976daba978a9cd959dc40e83739e5bb3a';

function checkedSource(bytes, pin, member) {
  if (createHash('sha256').update(bytes).digest('hex') !== pin) throw new Error('REGIONAL_RECEIPT_MOUNT_PREIMAGE_MISMATCH ' + member);
  return Buffer.from(bytes).toString('utf8');
}

function replaceOnce(source, before, after) {
  if (source.split(before).length !== 2) throw new Error('REGIONAL_RECEIPT_MOUNT_ANCHOR_MISMATCH');
  return source.replace(before, after);
}

const regionalCapabilities = String.raw`const OWNED_PARENT_REGIONAL_RECEIPT_LOCALES = [
    '/off-plan-dubai-fr-fr/' => 'fr-FR',
    '/off-plan-dubai-zh-hant-tw/' => 'zh-Hant-TW',
];

/** Review-only asset and connection capability for the two intake-only locale pages. */
function owned_parent_regional_receipt_recovery(array $binding, array $google): array {
    $scope = $binding['scope'];
    $path = $scope['path'];
    $locale = OWNED_PARENT_REGIONAL_RECEIPT_LOCALES[$path] ?? '';
    $callback = 'BSRE\RegionalReceiptRecovery\register_mounted_routes';
    if (!defined('BSRE_REGIONAL_RECEIPT_RECOVERY_REVIEW_ENABLED') || BSRE_REGIONAL_RECEIPT_RECOVERY_REVIEW_ENABLED !== true
        || $locale === '' || $binding['mode'] !== 'live' || $scope['kind'] !== 'service' || $scope['slug'] !== 'off-plan'
        || ($scope['country_alias'] ?? '') !== $locale || $google !== owned_parent_google_off()
        || owned_parent_url($binding['canonical'] ?? '', $path) === ''
        || !is_callable($callback) || has_action('rest_api_init', $callback) === false) return [];
    $asset = $locale . '/lead-regional-receipt-recovery.js';
    $asset_file = dirname(__DIR__) . '/assets/' . $asset;
    if (owned_parent_asset($asset) === '' || !is_file($asset_file) || !is_readable($asset_file)) return [];

    // The stock renderer can hold a locale when its protected source or notice is unavailable.
    $notice = offplan_form_privacy_notice($path);
    $variant = offplan_render_variant($binding, $_SERVER['REQUEST_URI'] ?? '', $notice['url']);
    if (($variant['locale'] ?? '') !== $locale) return [];
    $endpoints = [];
    foreach (['proof', 'status'] as $operation) {
        $suffix = 'bsre/v1/offplan-country/' . trim($path, '/') . '/receipt-recovery/' . $operation;
        $endpoint = owned_parent_url(rest_url($suffix), '/wp-json/' . $suffix);
        if ($endpoint === '') return [];
        $endpoints[] = $endpoint;
    }
    return $endpoints;
}

`;

/** Compose only the two exact reviewed UAE-mounted 0.2.35-r2 PHP members. */
export function buildRegionalReceiptMountCandidate({parent, presentation}) {
  let parentOutput = checkedSource(parent, REGIONAL_RECEIPT_PARENT_SHA256, 'parent-isolation.php');
  let presentationOutput = checkedSource(presentation, REGIONAL_RECEIPT_PRESENTATION_SHA256, 'presentation.php');
  parentOutput = replaceOnce(parentOutput, "'hi-IN/lead.js'], true)",
    "'hi-IN/lead.js','fr-FR/lead-regional-receipt-recovery.js','zh-Hant-TW/lead-regional-receipt-recovery.js'], true)");
  const capabilityAnchor = "/** This document's public capabilities; no option, cookie or server flag is changed. */";
  parentOutput = replaceOnce(parentOutput, capabilityAnchor, regionalCapabilities + capabilityAnchor);
  const uaeCapability = "    if ($receipt_recovery) $lead['uaeReceiptRecovery'] = true;";
  parentOutput = replaceOnce(parentOutput, uaeCapability, uaeCapability + '\n'
    + '    $regional_recovery = $interactive ? owned_parent_regional_receipt_recovery($binding, $google) : [];\n'
    + "    if ($regional_recovery) $lead['regionalReceiptRecovery'] = true;");
  parentOutput = replaceOnce(parentOutput, "'receipt_recovery' => $receipt_recovery,",
    "'receipt_recovery' => array_merge($receipt_recovery, $regional_recovery),");

  presentationOutput = replaceOnce(presentationOutput, '    $urls = [];', [
    '    $recovery_locale = OWNED_PARENT_REGIONAL_RECEIPT_LOCALES[$lead_config[\'countryOffplanPath\'] ?? \'\'] ?? \'\';',
    '    if ($country_alias && !$india_alias && $full_assets && $google_override === owned_parent_google_off()',
    "        && ($lead_config['regionalReceiptRecovery'] ?? false) === true && $recovery_locale !== ''",
    '        && $recovery_locale === $offplan_locale) {',
    "        $names[1] = $recovery_locale . '/lead-regional-receipt-recovery.js';",
    '    } else {',
    "        unset($lead_config['regionalReceiptRecovery']);",
    '    }',
    '    $urls = [];',
  ].join('\n'));
  return {parent: parentOutput, presentation: presentationOutput};
}
