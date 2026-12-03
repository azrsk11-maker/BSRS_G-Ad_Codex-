import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdirSync, mkdtempSync, readFileSync, rmdirSync, unlinkSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {test} from 'node:test';
import {buildUaeReceiptMountCandidate} from './build-uae-receipt-mount-candidate.mjs';
import {buildRegionalReceiptMountCandidate} from './build-regional-receipt-mount-candidate.mjs';

const input = process.env.BSRE_REGIONAL_RECEIPT_MOUNT_INPUT_DIR;
const php = process.env.BSRE_REGIONAL_RECEIPT_MOUNT_PHP || 'php';
const fr = '/off-plan-dubai-fr-fr/';
const tw = '/off-plan-dubai-zh-hant-tw/';
const origin = 'https://blackswanrealestate.ae';

test('rejects unpinned regional mount inputs without private files', () => {
  const fixture = '../../staging-lab/fixtures/bsre-enquiries/includes/';
  const publicParent = readFileSync(new URL(fixture + 'parent-isolation.php', import.meta.url));
  const publicPresentation = readFileSync(new URL(fixture + 'presentation.php', import.meta.url));
  assert.throws(() => buildRegionalReceiptMountCandidate({parent: '', presentation: ''}), /PREIMAGE_MISMATCH parent-isolation\.php/);
  assert.throws(() => buildRegionalReceiptMountCandidate({parent: publicParent, presentation: publicPresentation}),
    /PREIMAGE_MISMATCH parent-isolation\.php/);
});

// Evaluate the exact generated PHP. Stub only WordPress/native dependencies and capture the headers in CLI.
const fixture = String.raw`
namespace BSRE\RegionalReceiptRecovery {
    $case = json_decode($argv[2], true, 8, JSON_THROW_ON_ERROR);
    if (($case["hook"] ?? "") !== "not_callable") { function register_mounted_routes(): void {} }
}
namespace BSRE\ReceiptRecovery { function register_routes(): void {} }
namespace BSRE\Enquiries {
    define("ABSPATH", $argv[1]);
    const PLUGIN_VERSION = "fixture";
    const INDIA_OFFPLAN_PAGE_PATH = "/off-plan-dubai-en-in/";
    const OFFPLAN_COUNTRY_AD_POLICIES = ["/off-plan-dubai-fr-fr/" => true];
    if (array_key_exists("flag", $case)) define("BSRE_REGIONAL_RECEIPT_RECOVERY_REVIEW_ENABLED", $case["flag"]);
    define("BSRE_UAE_RECEIPT_RECOVERY_REVIEW_ENABLED", true);
    $path = $case["path"];
    $locale = $case["locale"] ?? "en";
    $country = $case["country"] ?? true;
    $slug = $path === "/enquire/resale/" ? "resale" : "off-plan";
    $_SERVER["REQUEST_URI"] = $path;

    function is_ssl() { return false; }
    function add_action($hook, $callback, $priority) { if ($hook === "rest_api_init") throw new \RuntimeException("Mount registered REST"); }
    function has_action($hook, $callback) {
        if ($hook === "rest_api_init" && $callback === "BSRE\\ReceiptRecovery\\register_routes") return 10;
        return $hook === "rest_api_init" && $callback === "BSRE\\RegionalReceiptRecovery\\register_mounted_routes"
            && ($GLOBALS["case"]["hook"] ?? "") !== "not_attached" ? 0 : false;
    }
    function home_url($path) { return "https://blackswanrealestate.ae" . $path; }
    function origin($url) {
        $parts = parse_url($url);
        return ($parts["scheme"] ?? "") === "https" && !isset($parts["user"])
            ? "https://" . ($parts["host"] ?? "") : "";
    }
    function rest_url($suffix) {
        if (str_contains($suffix, "/offplan-country/") && str_ends_with($suffix, "/receipt-recovery/status")) {
            if (($GLOBALS["case"]["unsafe"] ?? "") === "host") return "https://foreign.invalid/wp-json/" . $suffix;
            if (($GLOBALS["case"]["unsafe"] ?? "") === "path") return home_url("/wp-json/" . substr($suffix, 0, -6) . "unrelated");
            if (($GLOBALS["case"]["unsafe"] ?? "") === "query") return home_url("/wp-json/" . $suffix . "?token=extra");
        }
        return home_url("/wp-json/" . $suffix);
    }
    function plugin_dir_url($unused) {
        return ($GLOBALS["case"]["unsafe"] ?? "") === "asset" ? "https://foreign.invalid/plugins/" : home_url("/plugins/enquiries/");
    }
    function managed_native_page_id($id) { return $id; }
    function registered_service_page_id($slug) { return 26751; }
    function is_page() { return true; }
    function get_queried_object_id() { return 26751; }
    function get_option($name, $default) { return 26750; }
    function get_post_type($id) { return "page"; }
    function get_post_meta($id, $key, $single) { return "1"; }
    function get_post_field($field, $id, $format) { return $field === "post_parent" ? 26750 : ""; }
    function get_page_uri($id) { return $id === 26750 ? "enquire" : trim($GLOBALS["path"], "/"); }
    function get_post_status($id) { return "publish"; }
    function is_preview() { return ($GLOBALS["case"]["mode"] ?? "") === "preview"; }
    function current_user_can($action, $id) { return true; }
    function get_permalink($id) { return home_url($GLOBALS["path"]); }
    function ready() { return $GLOBALS["case"]["ready"] ?? true; }
    function offplan_country_binding($scope, $held) {
        $mode = $GLOBALS["case"]["mode"] ?? "live";
        return $mode === "held" ? $held : ["mode" => $mode, "scope" => $scope, "id" => 26770,
            "canonical" => $mode !== "live" ? "" : home_url($scope["path"])];
    }
    function offplan_india_binding($scope, $held) { return offplan_country_binding($scope, $held); }
    function offplan_country_rest_suffix($path, $phase) { return "/offplan-country/" . trim($path, "/") . "/" . $phase; }
    function offplan_presentation_locale($binding, $request) { return "en"; }
    function offplan_form_privacy_notice($path) { return ["url" => home_url("/property-enquiry-privacy-notice/"), "language" => "en"]; }
    function offplan_render_variant($binding, $request, $privacy) {
        return ($GLOBALS["case"]["variant"] ?? true) ? ["locale" => $GLOBALS["locale"]] : null;
    }
    function offplan_variant_files($locale) {
        return in_array($locale, ["de-DE", "fr-FR", "zh-Hant-TW"], true) ? [$locale . "/lead.js", $locale . "/consent-bridge.js"] : [];
    }
    function measurement_public_configuration() { return owned_parent_google_off(); }
    function india_offplan_google_for_binding($scope, $binding, $interactive) { return owned_parent_google_off(); }
    function offplan_country_ad_configuration($path) {
        if (!($GLOBALS["case"]["ads"] ?? false)) return owned_parent_google_off();
        return array_replace(owned_parent_google_off(), ["enabled" => true, "advertising_enabled" => true,
            "country_path" => $path, "runtime_endpoint" => rest_url("bsre/v1" . offplan_country_rest_suffix($path, "ad-runtime")),
            "status_endpoint" => rest_url("bsre/v1" . offplan_country_rest_suffix($path, "ad-status"))]);
    }
    function offplan_german_withdrawal_config($scope) { return []; }
    function nocache_headers() {}
    function header($value, $replace) { $GLOBALS["headers"][] = $value; }
    function privacy_url() { return home_url("/property-enquiry-privacy-notice/"); }
    function esc_url($value) { return $value; }
    function esc_attr($value) { return $value; }
    function wp_json_encode($value, $flags) { return json_encode($value, $flags); }

    $inputs = ($argv[3] ?? "") === "baseline" ? "-baseline.php" : ".php";
    require $argv[1] . "/includes/parent-isolation" . $inputs;
    require $argv[1] . "/includes/presentation" . $inputs;
    $scope = ["kind" => "service", "slug" => $slug, "path" => $path];
    if ($country) $scope["country_alias"] = $locale;
    $document = owned_parent_document($scope);
    $headers = [];
    $protected = owned_parent_send_headers($document);
    $html = $protected ? render_frontend_scripts($document["lead"], $document["google"], $document["nonce"],
        $document["full_assets"], $locale, $path === INDIA_OFFPLAN_PAGE_PATH, $country) : "";
    echo json_encode(["headers" => $headers, "html" => $html, "recovery" => $document["receipt_recovery"],
        "traversal" => owned_parent_asset("../fr-FR/lead-regional-receipt-recovery.js")], JSON_THROW_ON_ERROR);
}
`;

function runPhp(args) {
  const result = spawnSync(php, ['-n', ...args], {encoding: 'utf8', timeout: 10000});
  assert.ifError(result.error);
  assert.equal(result.status, 0, result.stderr || result.stdout);
  return result.stdout;
}

test('exact UAE-mounted inputs derive and lint French/Taiwan-only runtime mount', {
  skip: input ? false : 'Set BSRE_REGIONAL_RECEIPT_MOUNT_INPUT_DIR to the private exact 0.2.35-r2 includes and configure PHP CLI.',
}, async t => {
  const baseline = buildUaeReceiptMountCandidate({
    parent: readFileSync(join(input, 'parent-isolation.php')),
    presentation: readFileSync(join(input, 'presentation.php')),
  });
  const candidate = buildRegionalReceiptMountCandidate(baseline);
  assert.throws(() => buildRegionalReceiptMountCandidate({...baseline, parent: baseline.parent + '\n'}),
    /PREIMAGE_MISMATCH parent-isolation\.php/);
  assert.throws(() => buildRegionalReceiptMountCandidate({...baseline, presentation: baseline.presentation + '\n'}),
    /PREIMAGE_MISMATCH presentation\.php/);

  const root = mkdtempSync(join(tmpdir(), 'bsre-regional-receipt-mount-'));
  const paths = [];
  const dirs = [];
  function dir(path) { mkdirSync(join(root, path)); dirs.push(path); }
  function store(path, bytes) { writeFileSync(join(root, path), bytes); paths.push(path); }
  const normalizeNonce = value => value.replace(/(?:nonce-|nonce=")[a-f0-9]{48}/g, '<nonce>');
  const french = {path: fr, locale: 'fr-FR', flag: true};
  const taiwan = {path: tw, locale: 'zh-Hant-TW', flag: true};
  const cases = [
    ['French intake only', french, true],
    ['Traditional Chinese intake only', taiwan, true],
    ['flag absent', {path: fr, locale: 'fr-FR'}],
    ['flag string', {...french, flag: 'true'}],
    ['mounted hook missing', {...french, hook: 'not_attached'}],
    ['mounted callback absent', {...french, hook: 'not_callable'}],
    ['foreign REST URL', {...french, unsafe: 'host'}],
    ['unexpected REST path', {...french, unsafe: 'path'}],
    ['REST URL with query', {...french, unsafe: 'query'}],
    ['foreign plugin asset base', {...french, unsafe: 'asset'}],
    ['localized source held', {...french, variant: false}],
    ['nonmatching locale', {...french, locale: 'zh-Hant-TW'}],
    ['country with measurement active', {...french, ads: true}],
    ['authorized draft preview', {...french, mode: 'preview'}],
    ['unbound page', {...french, mode: 'held'}],
    ['intake unavailable', {...french, ready: false}],
    ['Taiwan English unchanged', {...french, path: '/off-plan-dubai-en-tw/', locale: 'en-TW'}],
    ['France English unchanged', {...french, path: '/off-plan-dubai-en-fr/', locale: 'en-FR'}],
    ['German unchanged', {...french, path: '/off-plan-dubai-de-de/', locale: 'de-DE'}],
    ['India English unchanged', {...french, path: '/off-plan-dubai-en-in/', locale: 'en', country: false}],
    ['UAE recovery unchanged', {...french, path: '/enquire/off-plan/', locale: 'en', country: false}],
    ['resale unchanged', {...french, path: '/enquire/resale/', locale: 'en', country: false}],
    ['distinct local French asset missing', french],
  ];
  try {
    for (const path of ['includes', 'assets', 'assets/fr-FR', 'assets/zh-Hant-TW', 'templates', 'templates/source']) dir(path);
    store('includes/parent-isolation.php', candidate.parent);
    store('includes/presentation.php', candidate.presentation);
    store('includes/parent-isolation-baseline.php', baseline.parent);
    store('includes/presentation-baseline.php', baseline.presentation);
    for (const name of ['offplan-india', 'offplan-country-pages', 'offplan-india-measurement', 'offplan-locale', 'offplan-variant']) {
      store('includes/' + name + '.php', '<?php');
    }
    for (const name of ['off-plan', 'resale']) store('templates/source/' + name + '.html', '<p>Fixture</p>');
    store('assets/lead-receipt-recovery.js', '/* Fixture UAE asset. */');
    for (const locale of ['fr-FR', 'zh-Hant-TW']) store('assets/' + locale + '/lead-regional-receipt-recovery.js', '/* Fixture regional asset. */');
    store('fixture.php', '<?php\n' + fixture);
    for (const member of ['parent-isolation.php', 'presentation.php']) {
      assert.match(runPhp(['-l', join(root, 'includes', member)]), /No syntax errors detected/);
    }
    for (const [name, config, active = false] of cases) await t.test(name, () => {
      if (name === 'distinct local French asset missing') {
        const asset = 'assets/fr-FR/lead-regional-receipt-recovery.js';
        unlinkSync(join(root, asset));
        paths.splice(paths.indexOf(asset), 1);
      }
      const args = [join(root, 'fixture.php'), root, JSON.stringify(config)];
      const result = JSON.parse(runPhp(args));
      const original = JSON.parse(runPhp([...args, 'baseline']));
      const endpoints = ['proof', 'status'].map(op => origin + '/wp-json/bsre/v1/offplan-country' + config.path + 'receipt-recovery/' + op);
      const asset = '/' + config.locale + '/lead-regional-receipt-recovery.js?';
      assert.deepEqual(result.recovery, active ? endpoints : original.recovery);
      assert.equal(result.traversal, '');
      assert.equal(result.html.includes('"regionalReceiptRecovery":true'), active);
      assert.equal(result.html.includes(asset), active);
      const normalizedHeaders = result.headers.map(line => normalizeNonce(line.replace(endpoints.join(' ') + ' ', '')));
      assert.deepEqual(normalizedHeaders, original.headers.map(normalizeNonce));
      if (active) {
        const policy = result.headers.find(line => line.startsWith('Content-Security-Policy:'));
        const connections = policy.split('; ').find(value => value.startsWith('connect-src ')).split(' ');
        assert.deepEqual(connections.filter(url => url.includes('/receipt-recovery/')), endpoints);
      }
      const originalAsset = '/' + config.locale + '/lead.js?';
      const normalizedHtml = normalizeNonce(result.html.replace(asset, originalAsset).replace(',"regionalReceiptRecovery":true', ''));
      assert.equal(normalizedHtml, normalizeNonce(original.html));
    });
  } finally {
    for (const path of paths) unlinkSync(join(root, path));
    for (const path of dirs.reverse()) rmdirSync(join(root, path));
    rmdirSync(root);
  }
});
