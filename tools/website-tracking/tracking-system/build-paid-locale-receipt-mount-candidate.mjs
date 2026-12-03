import {createHash} from 'node:crypto';

export const PAID_LOCALE_RECEIPT_PARENT_SHA256 = 'a91832a572f4c548e9396d8ae25e559251022a7f4061cc2ec0b79944fbdb264e';
export const PAID_LOCALE_RECEIPT_PRESENTATION_SHA256 = '3a81dc99250cdc54e9c67ee904cf8e3c4d55ee797ac4585971208d0a5e757f84';

function checkedSource(bytes, pin, member) {
  if (createHash('sha256').update(bytes).digest('hex') !== pin) {
    throw new Error('PAID_LOCALE_RECEIPT_MOUNT_PREIMAGE_MISMATCH ' + member);
  }
  return Buffer.from(bytes).toString('utf8');
}

function replaceOnce(source, before, after) {
  if (source.split(before).length !== 2) throw new Error('PAID_LOCALE_RECEIPT_MOUNT_ANCHOR_MISMATCH');
  return source.replace(before, after);
}

const capabilities = String.raw`const OWNED_PARENT_PAID_LOCALE_RECEIPT_LOCALES = [
    '/off-plan-dubai-de-de/' => 'de-DE',
    '/off-plan-dubai-en-de/' => 'en-DE',
    '/off-plan-dubai-en-fr/' => 'en-FR',
    '/off-plan-dubai-en-tw/' => 'en-TW',
];

function owned_parent_paid_locale_receipt_enabled(): bool {
    $callback = 'BSRE\RegionalReceiptRecovery\register_mounted_routes';
    return defined('BSRE_REGIONAL_RECEIPT_RECOVERY_REVIEW_ENABLED') && BSRE_REGIONAL_RECEIPT_RECOVERY_REVIEW_ENABLED === true
        && defined('BSRE_PAID_LOCALE_RECEIPT_RECOVERY_REVIEW_ENABLED') && BSRE_PAID_LOCALE_RECEIPT_RECOVERY_REVIEW_ENABLED === true
        && is_callable($callback) && has_action('rest_api_init', $callback) !== false;
}

/** Use the existing native Ads-only configuration without changing its settings. */
function owned_parent_paid_locale_receipt_google(string $path, ?array $google): bool {
    if ($google === owned_parent_google_off()) return true;
    if (($google['enabled'] ?? null) !== true || ($google['advertising_enabled'] ?? null) !== true
        || ($google['analytics_enabled'] ?? null) !== false || ($google['country_path'] ?? null) !== $path) return false;
    foreach (['runtime_endpoint' => 'ad-runtime', 'status_endpoint' => 'ad-status', 'choice_endpoint' => 'ad-choice'] as $key => $phase) {
        $expected = '/wp-json/bsre/v1' . offplan_country_rest_suffix($path, $phase);
        if (owned_parent_url($google[$key] ?? null, $expected) === '') return false;
    }
    return true;
}

/** Add two owned status-only endpoints to an existing live paid-country document. */
function owned_parent_paid_locale_receipt_recovery(array $binding, array $google): array {
    $scope = $binding['scope'];
    $path = $scope['path'];
    $locale = OWNED_PARENT_PAID_LOCALE_RECEIPT_LOCALES[$path] ?? '';
    if ($locale === '' || !owned_parent_paid_locale_receipt_enabled() || $binding['mode'] !== 'live'
        || $scope['kind'] !== 'service' || $scope['slug'] !== 'off-plan' || ($scope['country_preview_only'] ?? false)
        || ($scope['country_alias'] ?? '') !== $locale || (OFFPLAN_COUNTRY_PATHS[$path] ?? '') !== $locale
        || !isset(OFFPLAN_COUNTRY_AD_POLICIES[$path]) || owned_parent_url($binding['canonical'] ?? '', $path) === ''
        || !owned_parent_paid_locale_receipt_google($path, $google)) return [];
    $asset = $locale . '/lead-regional-receipt-recovery.js';
    $asset_file = dirname(__DIR__) . '/assets/' . $asset;
    if (owned_parent_asset($asset) === '' || !is_file($asset_file) || !is_readable($asset_file)
        || owned_parent_source('off-plan') === null) return [];
    $notice = offplan_form_privacy_notice($path);
    if (owned_parent_url($notice['url'] ?? null) === '') return [];
    if ($locale === 'de-DE') {
        $variant = offplan_render_variant($binding, $_SERVER['REQUEST_URI'] ?? '', $notice['url']);
        if (($variant['locale'] ?? '') !== $locale) return [];
    }
    $endpoints = [];
    foreach (['proof', 'status'] as $operation) {
        $suffix = 'bsre/v1' . offplan_country_rest_suffix($path, 'receipt-recovery/' . $operation);
        $endpoint = owned_parent_url(rest_url($suffix), '/wp-json/' . $suffix);
        if ($endpoint === '') return [];
        $endpoints[] = $endpoint;
    }
    return $endpoints;
}

`;

/** Compose over the exact regional-mounted 0.2.35-r2 PHP members. */
export function buildPaidLocaleReceiptMountCandidate({parent, presentation}) {
  let parentOutput = checkedSource(parent, PAID_LOCALE_RECEIPT_PARENT_SHA256, 'parent-isolation.php');
  let presentationOutput = checkedSource(presentation, PAID_LOCALE_RECEIPT_PRESENTATION_SHA256, 'presentation.php');
  const finalRegionalAsset = "'zh-Hant-TW/lead-regional-receipt-recovery.js'";
  const paidAssets = ['de-DE', 'en-DE', 'en-FR', 'en-TW'].map(locale => `'${locale}/lead-regional-receipt-recovery.js'`);
  parentOutput = replaceOnce(parentOutput, finalRegionalAsset + '], true)',
    [finalRegionalAsset, ...paidAssets].join(',') + '], true)');
  const capabilityAnchor = "/** This document's public capabilities; no option, cookie or server flag is changed. */";
  parentOutput = replaceOnce(parentOutput, capabilityAnchor, capabilities + capabilityAnchor);
  const regionalFlag = "    if ($regional_recovery) $lead['regionalReceiptRecovery'] = true;";
  parentOutput = replaceOnce(parentOutput, regionalFlag,
    '    if ($interactive && !$regional_recovery) $regional_recovery = owned_parent_paid_locale_receipt_recovery($binding, $google);\n'
    + regionalFlag);

  const regionalLocale = "    $recovery_locale = OWNED_PARENT_REGIONAL_RECEIPT_LOCALES[$lead_config['countryOffplanPath'] ?? ''] ?? '';";
  presentationOutput = replaceOnce(presentationOutput, regionalLocale, regionalLocale + '\n'
    + "    $paid_path = $lead_config['countryOffplanPath'] ?? '';\n"
    + "    $paid_locale = OWNED_PARENT_PAID_LOCALE_RECEIPT_LOCALES[$paid_path] ?? '';");
  const originalFallback = "    } else {\n        unset($lead_config['regionalReceiptRecovery']);";
  presentationOutput = replaceOnce(presentationOutput, originalFallback, String.raw`    } elseif ($country_alias && !$india_alias && $full_assets && $paid_locale !== ''
        && ($lead_config['regionalReceiptRecovery'] ?? false) === true && owned_parent_paid_locale_receipt_enabled()
        && $offplan_locale === ($paid_locale === 'de-DE' ? 'de-DE' : 'en')
        && owned_parent_paid_locale_receipt_google($paid_path, $google_override)) {
        $names[$country_ads ? 2 : 1] = $paid_locale . '/lead-regional-receipt-recovery.js';
${originalFallback}`);
  return {parent: parentOutput, presentation: presentationOutput};
}
