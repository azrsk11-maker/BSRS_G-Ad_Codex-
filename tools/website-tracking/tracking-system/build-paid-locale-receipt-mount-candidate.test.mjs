import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {mkdirSync, mkdtempSync, readFileSync, rmdirSync, unlinkSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {test} from 'node:test';
import {buildPaidLocaleReceiptMountCandidate} from './build-paid-locale-receipt-mount-candidate.mjs';

const review = process.env.BSRE_PAID_LOCALE_RECEIPT_TEST_REGIONAL_REVIEW;
const php = process.env.BSRE_PAID_LOCALE_RECEIPT_TEST_PHP || 'php';
const origin = 'https://blackswanrealestate.ae';
const locales = ['de-DE', 'en-DE', 'en-FR', 'en-TW'];
const pathFor = locale => `/off-plan-dubai-${locale.toLowerCase()}/`;
const expectedStockAsset = locale => locale === 'de-DE' ? 'de-DE/lead.js' : 'lead.js';
const digest = data => createHash('sha256').update(data).digest('hex');

test('rejects unpinned paid-locale mount inputs without private files', () => {
  assert.throws(() => buildPaidLocaleReceiptMountCandidate({parent: '', presentation: ''}),
    /PAID_LOCALE_RECEIPT_MOUNT_PREIMAGE_MISMATCH parent-isolation\.php/);
  const fixture = '../../staging-lab/fixtures/bsre-enquiries/includes/';
  assert.throws(() => buildPaidLocaleReceiptMountCandidate({
    parent: readFileSync(new URL(fixture + 'parent-isolation.php', import.meta.url)),
    presentation: readFileSync(new URL(fixture + 'presentation.php', import.meta.url)),
  }), /PAID_LOCALE_RECEIPT_MOUNT_PREIMAGE_MISMATCH parent-isolation\.php/);
});

// Execute the exact generated PHP against bounded synthetic WordPress dependencies.
const fixture = String.raw`
namespace BSRE\RegionalReceiptRecovery {
    $case = json_decode($argv[2], true, 8, JSON_THROW_ON_ERROR);
    if (($case['hook'] ?? '') !== 'no_callback') { function register_mounted_routes(): void {} }
}
namespace BSRE\ReceiptRecovery { function register_routes(): void {} }
namespace BSRE\Enquiries {
    define('ABSPATH', $argv[1]);
    const PLUGIN_VERSION = '0.2.35';
    const INDIA_OFFPLAN_PAGE_PATH = '/off-plan-dubai-en-in/';
    const OFFPLAN_COUNTRY_PATHS = [
        '/off-plan-dubai-de-de/' => 'de-DE', '/off-plan-dubai-en-de/' => 'en-DE',
        '/off-plan-dubai-en-fr/' => 'en-FR', '/off-plan-dubai-en-tw/' => 'en-TW',
        '/off-plan-dubai-fr-fr/' => 'fr-FR', '/off-plan-dubai-zh-hant-tw/' => 'zh-Hant-TW',
        '/off-plan-dubai-ar-ae/' => 'ar-AE', '/off-plan-dubai-hi-in/' => 'hi-IN',
    ];
    const OFFPLAN_COUNTRY_AD_POLICIES = [
        '/off-plan-dubai-de-de/' => true, '/off-plan-dubai-en-de/' => true,
        '/off-plan-dubai-en-fr/' => true, '/off-plan-dubai-en-tw/' => true,
    ];
    foreach (['regional' => 'REGIONAL', 'paid' => 'PAID_LOCALE'] as $key => $flag) {
        if (array_key_exists($key, $case)) define('BSRE_' . $flag . '_RECEIPT_RECOVERY_REVIEW_ENABLED', $case[$key]);
    }
    define('BSRE_UAE_RECEIPT_RECOVERY_REVIEW_ENABLED', true);
    $path = $case['path'];
    $alias = $case['alias'] ?? OFFPLAN_COUNTRY_PATHS[$path] ?? '';
    $locale = $case['renderer'] ?? (str_starts_with($alias, 'en-') || $alias === '' ? 'en' : $alias);
    $_SERVER['REQUEST_URI'] = $path;

    function is_ssl() { return false; }
    function add_action($hook, $callback, $priority) { if ($hook === 'rest_api_init') throw new \RuntimeException('Unexpected REST route'); }
    function has_action($hook, $callback) {
        if ($hook !== 'rest_api_init') return false;
        if ($callback === 'BSRE\ReceiptRecovery\register_routes') return 10;
        return $callback === 'BSRE\RegionalReceiptRecovery\register_mounted_routes'
            && ($GLOBALS['case']['hook'] ?? '') !== 'no_action' ? 0 : false;
    }
    function home_url($path) { return 'https://blackswanrealestate.ae' . $path; }
    function origin($url) { return parse_url($url, PHP_URL_SCHEME) . '://' . parse_url($url, PHP_URL_HOST); }
    function rest_url($suffix) {
        $path = '/wp-json/' . $suffix;
        return match ($GLOBALS['case']['unsafe'] ?? '') {
            'proof_host' => str_ends_with($suffix, 'receipt-recovery/proof') ? 'https://foreign.invalid' . $path : home_url($path),
            'status_query' => str_ends_with($suffix, 'receipt-recovery/status') ? home_url($path . '?x=1') : home_url($path),
            'ad_choice' => str_ends_with($suffix, 'ad-choice') ? home_url('/not-the-choice') : home_url($path),
            default => home_url($path),
        };
    }
    function plugin_dir_url($unused) { return home_url('/plugins/enquiries/'); }
    function is_readable($path) { return !($GLOBALS['case']['unreadable'] ?? false) && \is_readable($path); }
    function managed_native_page_id($id) { return $id; }
    function registered_service_page_id($slug) { return 26751; }
    function is_page() { return true; }
    function get_queried_object_id() { return 26751; }
    function get_option($name, $default) { return 26750; }
    function get_post_type($id) { return 'page'; }
    function get_post_meta($id, $key, $single) { return '1'; }
    function get_post_field($field, $id, $format) { return $field === 'post_parent' ? 26750 : ''; }
    function get_page_uri($id) { return $id === 26750 ? 'enquire' : trim($GLOBALS['path'], '/'); }
    function get_post_status($id) { return 'publish'; }
    function is_preview() { return false; }
    function get_permalink($id) { return home_url($GLOBALS['path']); }
    function ready() { return $GLOBALS['case']['ready'] ?? true; }
    function offplan_country_binding($scope, $held) {
        $mode = $GLOBALS['case']['mode'] ?? 'live';
        return $mode === 'held' ? $held : ['mode' => $mode, 'scope' => $scope, 'id' => 26770,
            'canonical' => $mode !== 'live' ? '' : home_url($GLOBALS['case']['canonical'] ?? $scope['path'])];
    }
    function offplan_india_binding($scope, $held) { return offplan_country_binding($scope, $held); }
    function offplan_country_rest_suffix($path, $phase) { return '/offplan-country/' . trim($path, '/') . '/' . $phase; }
    function offplan_presentation_locale($binding, $request) { return 'en'; }
    function offplan_form_privacy_notice($path) {
        return ['url' => ($GLOBALS['case']['notice'] ?? true) ? privacy_url() : '', 'language' => 'en'];
    }
    function offplan_render_variant($binding, $request, $privacy) {
        return ($GLOBALS['case']['variant'] ?? true) ? ['locale' => $GLOBALS['locale']] : null;
    }
    function offplan_variant_files($locale) {
        return in_array($locale, ['de-DE', 'fr-FR', 'zh-Hant-TW', 'ar-AE', 'hi-IN'], true)
            ? [$locale . '/lead.js', 'consent-bridge.js'] : [];
    }
    function measurement_public_configuration() { return owned_parent_google_off(); }
    function india_offplan_google_for_binding($scope, $binding, $interactive) { return owned_parent_google_off(); }
    function offplan_country_ad_configuration($path) {
        if (!($GLOBALS['case']['ads'] ?? false)) return owned_parent_google_off();
        $values = ['enabled' => true, 'advertising_enabled' => true, 'country_path' => $GLOBALS['case']['ads_path'] ?? $path,
            'analytics_enabled' => $GLOBALS['case']['analytics'] ?? false];
        foreach (['runtime', 'status', 'choice'] as $phase) {
            $values[$phase . '_endpoint'] = rest_url('bsre/v1' . offplan_country_rest_suffix($path, 'ad-' . $phase));
        }
        return array_replace(owned_parent_google_off(), $values);
    }
    function offplan_german_withdrawal_config($scope) {
        return ($GLOBALS['case']['withdrawal'] ?? false) ? ['endpoint' => home_url('/wp-json/bsre/v1/offplan-german-withdrawal')] : [];
    }
    function nocache_headers() {}
    function header($value, $replace) { $GLOBALS['headers'][] = $value; }
    function privacy_url() { return home_url('/property-enquiry-privacy-notice/'); }
    function esc_url($value) { return $value; }
    function esc_attr($value) { return $value; }
    function wp_json_encode($value, $flags) { return json_encode($value, $flags); }

    $suffix = ($argv[3] ?? '') === 'baseline' ? '-baseline.php' : '.php';
    require $argv[1] . '/includes/parent-isolation' . $suffix;
    require $argv[1] . '/includes/presentation' . $suffix;
    $scope = ['kind' => 'service', 'slug' => $path === '/enquire/resale/' ? 'resale' : 'off-plan', 'path' => $path];
    if ($alias !== '') $scope['country_alias'] = $alias;
    if ($case['preview_only'] ?? false) $scope['country_preview_only'] = true;
    $document = owned_parent_document($scope);
    $headers = [];
    $html = owned_parent_send_headers($document) ? render_frontend_scripts($document['lead'], $document['google'],
        $document['nonce'], $document['full_assets'], $locale, $path === INDIA_OFFPLAN_PAGE_PATH, $alias !== '') : '';
    echo json_encode(['headers' => $headers, 'html' => $html, 'google' => $document['google'],
        'recovery' => $document['receipt_recovery'], 'traversal' => owned_parent_asset('../de-DE/lead-regional-receipt-recovery.js')], JSON_THROW_ON_ERROR);
}
`;

function runPhp(args) {
  const result = spawnSync(php, ['-n', ...args], {encoding: 'utf8', timeout: 10000});
  assert.ifError(result.error);
  assert.equal(result.status, 0, result.stderr || result.stdout);
  return result.stdout;
}

test('exact prior regional mount yields four paid locale script and CSP deltas', {
  skip: review ? false : 'Set BSRE_PAID_LOCALE_RECEIPT_TEST_REGIONAL_REVIEW to the exact private regional review directory.',
}, async t => {
  const includes = join(review, 'review', 'wordpress-plugin', 'includes');
  const baseline = {parent: readFileSync(join(includes, 'parent-isolation.php')),
    presentation: readFileSync(join(includes, 'presentation.php'))};
  const mounted = buildPaidLocaleReceiptMountCandidate(baseline);
  assert.deepEqual(mounted, buildPaidLocaleReceiptMountCandidate(baseline));
  assert.equal(digest(mounted.parent), '2c598ff891a416afa93d4db41926731e4d29dd3bd94b9c40d37eb9734805f8d4');
  assert.equal(digest(mounted.presentation), '4d427a9e81df16bc55f0c8cc1152bee49c9e22ee6260e51e17b59002c0505822');
  for (const [key, member] of [['parent', 'parent-isolation.php'], ['presentation', 'presentation.php']]) {
    assert.throws(() => buildPaidLocaleReceiptMountCandidate({...baseline, [key]: Buffer.concat([baseline[key], Buffer.from('\n')])}),
      new RegExp('PAID_LOCALE_RECEIPT_MOUNT_PREIMAGE_MISMATCH ' + member.replace('.', '\\.')));
  }
  const root = mkdtempSync(join(tmpdir(), 'bsre-paid-receipt-mount-'));
  const files = [];
  const dirs = [];
  function dir(path) { mkdirSync(join(root, path)); dirs.push(path); }
  function store(path, bytes) { writeFileSync(join(root, path), bytes); files.push(path); }
  const normalize = value => value.replace(/(?:nonce-|nonce=")[a-f0-9]{48}/g, '<nonce>');
  const allowed = locale => ({path: pathFor(locale), regional: true, paid: true});
  const german = allowed('de-DE');
  const euEnglish = allowed('en-DE');
  const cases = [
    ...locales.flatMap(locale => [
      [`${locale} with measurement disabled`, {...allowed(locale), withdrawal: locale === 'de-DE'}, locale],
      [`${locale} with existing advertising-only consent and runtime`, {...allowed(locale), ads: true}, locale],
    ]),
    ['paid flag absent', {...german, paid: undefined}],
    ['paid flag string', {...german, paid: 'true'}],
    ['regional flag absent', {...german, regional: undefined}],
    ['regional flag integer', {...german, regional: 1}],
    ['callback missing', {...german, hook: 'no_callback'}],
    ['callback unregistered', {...german, hook: 'no_action'}],
    ['missing draft binding', {...german, mode: 'held'}],
    ['native preview', {...german, mode: 'preview'}],
    ['preview path', {...german, preview_only: true}],
    ['native intake unavailable', {...german, ready: false}],
    ['wrong native alias', {...german, alias: 'en-DE'}],
    ['wrong canonical path', {...german, canonical: pathFor('en-DE')}],
    ['German guarded source invalid', {...german, variant: false}],
    ['English privacy notice unavailable', {...euEnglish, notice: false}],
    ['unsafe proof host', {...euEnglish, unsafe: 'proof_host'}],
    ['unsafe status query', {...euEnglish, unsafe: 'status_query'}],
    ['different Ads country path', {...euEnglish, ads: true, ads_path: pathFor('en-TW')}],
    ['unverified native choice endpoint', {...euEnglish, ads: true, unsafe: 'ad_choice'}],
    ['analytics mixed into country Ads mode', {...euEnglish, ads: true, analytics: true}],
    ['unreadable locale asset', {...euEnglish, unreadable: true}],
    ['public German withdrawal projection unchanged without paid flag', {...german, paid: false, withdrawal: true}],
    ...['fr-FR', 'zh-Hant-TW', 'ar-AE', 'hi-IN', 'en-IN'].map(locale => [`${locale} baseline retained`, allowed(locale)]),
    ['UAE canonical mount retained', {...german, path: '/enquire/off-plan/'}],
    ['resale retained', {...german, path: '/enquire/resale/'}],
  ];
  try {
    for (const path of ['includes', 'assets', 'templates', 'templates/source',
      ...[...locales, 'fr-FR', 'zh-Hant-TW'].map(locale => `assets/${locale}`)]) dir(path);
    for (const [key, member] of [['parent', 'parent-isolation'], ['presentation', 'presentation']]) {
      store(`includes/${member}.php`, mounted[key]);
      store(`includes/${member}-baseline.php`, baseline[key]);
      assert.match(runPhp(['-l', join(root, 'includes', member + '.php')]), /No syntax errors detected/);
    }
    for (const name of ['offplan-india', 'offplan-country-pages', 'offplan-india-measurement', 'offplan-locale', 'offplan-variant']) {
      store(`includes/${name}.php`, '<?php');
    }
    for (const name of ['off-plan', 'resale']) store(`templates/source/${name}.html`, '<p>Synthetic fixture</p>');
    for (const locale of [...locales, 'fr-FR', 'zh-Hant-TW']) {
      store(`assets/${locale}/lead-regional-receipt-recovery.js`, '/* Synthetic fixture. */');
    }
    store('assets/lead-receipt-recovery.js', '/* Synthetic UAE fixture. */');
    store('fixture.php', '<?php\n' + fixture);
    for (const [name, config, locale] of cases) await t.test(name, () => {
      const args = [join(root, 'fixture.php'), root, JSON.stringify(config)];
      const result = JSON.parse(runPhp(args));
      const original = JSON.parse(runPhp([...args, 'baseline']));
      assert.equal(result.traversal, '');
      assert.deepEqual(result.google, original.google);
      if (!locale) {
        assert.deepEqual(result.recovery, original.recovery);
        assert.deepEqual(result.headers.map(normalize), original.headers.map(normalize));
        assert.equal(normalize(result.html), normalize(original.html));
        return;
      }
      const endpoints = ['proof', 'status'].map(op => origin + '/wp-json/bsre/v1/offplan-country' + config.path + 'receipt-recovery/' + op);
      assert.deepEqual(result.recovery, endpoints);
      const policy = result.headers.find(value => value.startsWith('Content-Security-Policy:'));
      const injected = policy.split('; ').find(value => value.startsWith('connect-src ')).split(' ');
      assert.deepEqual(injected.filter(url => url.includes('/receipt-recovery/')), endpoints);
      assert.deepEqual(result.headers.map(value => normalize(value.replace(endpoints.join(' ') + ' ', ''))), original.headers.map(normalize));
      const client = `/assets/${locale}/lead-regional-receipt-recovery.js?`;
      assert.equal(result.html.split(client).length, 2);
      assert.match(result.html, /"regionalReceiptRecovery":true/);
      assert.equal(normalize(result.html.replace(client, `/assets/${expectedStockAsset(locale)}?`)
        .replace(',"regionalReceiptRecovery":true', '')), normalize(original.html));
    });
  } finally {
    for (const path of files.reverse()) unlinkSync(join(root, path));
    for (const path of dirs.reverse()) rmdirSync(join(root, path));
    rmdirSync(root);
  }
});
