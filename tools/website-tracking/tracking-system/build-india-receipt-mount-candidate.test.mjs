import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdirSync, mkdtempSync, readFileSync, rmdirSync, unlinkSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {test} from 'node:test';
import {buildIndiaReceiptMountCandidate} from './build-india-receipt-mount-candidate.mjs';

const input = process.env.BSRE_INDIA_RECEIPT_MOUNT_INPUT_DIR;
const php = process.env.BSRE_INDIA_RECEIPT_MOUNT_PHP || 'php';
const india = '/off-plan-dubai-en-in/';
const origin = 'https://blackswanrealestate.ae';

test('rejects unpinned India receipt mount inputs without private files', () => {
  const fixture = '../../staging-lab/fixtures/bsre-enquiries/includes/';
  const parent = readFileSync(new URL(fixture + 'parent-isolation.php', import.meta.url));
  const presentation = readFileSync(new URL(fixture + 'presentation.php', import.meta.url));
  assert.throws(() => buildIndiaReceiptMountCandidate({parent: '', presentation: ''}), /PREIMAGE_MISMATCH parent-isolation\.php/);
  assert.throws(() => buildIndiaReceiptMountCandidate({parent, presentation}), /PREIMAGE_MISMATCH parent-isolation\.php/);
});

// Run the actual derived PHP against a native-view fixture with an isolated header sink.
const fixture = String.raw`
namespace BSRE\IndiaReceiptRecovery {
    $case = json_decode($argv[2], true, 8, JSON_THROW_ON_ERROR);
    $proofs = 0;
    if (($case["missing"] ?? "") !== "loader") { function register_routes(): void {} }
    if (($case["missing"] ?? "") !== "page_proof") {
        function page_proof(int $issued): string {
            $GLOBALS["proofs"]++;
            if ($issued < time() - 2 || $issued > time() || ($GLOBALS["case"]["invalid_proof"] ?? false)) return "";
            return "1800000000." . str_repeat("a", 64);
        }
    }
}
namespace BSRE\ReceiptRecovery { function register_routes(): void {} }
namespace BSRE\Enquiries {
    define("ABSPATH", $argv[1]);
    const PLUGIN_VERSION = "fixture";
    const INDIA_OFFPLAN_PAGE_PATH = "/off-plan-dubai-en-in/";
    const INDIA_OFFPLAN_PAGE_ID = 26865;
    const OFFPLAN_COUNTRY_PATHS = ["/off-plan-dubai-hi-in/" => "hi-IN"];
    const OFFPLAN_COUNTRY_AD_POLICIES = [];
    if (array_key_exists("flag", $case)) define("BSRE_INDIA_RECEIPT_RECOVERY_REVIEW_ENABLED", $case["flag"]);
    define("BSRE_UAE_RECEIPT_RECOVERY_REVIEW_ENABLED", true);
    if (($case["missing"] ?? "") !== "capture") { function india_receipt_capture_scope(): string { return ""; } }
    $path = $case["path"];
    $locale = $case["locale"] ?? "en";
    $country = $case["country"] ?? false;
    $slug = $path === "/enquire/resale/" ? "resale" : "off-plan";
    $_SERVER["REQUEST_URI"] = $path;

    function is_ssl() { return false; }
    function add_action($hook, $callback, $priority) { if ($hook === "rest_api_init") throw new \RuntimeException("Mount registered REST"); }
    function has_action($hook, $callback) {
        if ($hook !== "rest_api_init") return false;
        if ($callback === "BSRE\\ReceiptRecovery\\register_routes") return 10;
        return $callback === "BSRE\\IndiaReceiptRecovery\\register_routes"
            && ($GLOBALS["case"]["missing"] ?? "") !== "hook" ? 0 : false;
    }
    function home_url($path) { return "https://blackswanrealestate.ae" . $path; }
    function origin($url) {
        $parts = parse_url($url);
        return ($parts["scheme"] ?? "") === "https" && !isset($parts["user"])
            ? "https://" . ($parts["host"] ?? "") : "";
    }
    function rest_url($suffix) {
        if ($suffix === "bsre/v1/india/receipt-recovery/status") {
            if (($GLOBALS["case"]["unsafe"] ?? "") === "host") return "https://foreign.invalid/wp-json/" . $suffix;
            if (($GLOBALS["case"]["unsafe"] ?? "") === "path") return home_url("/wp-json/bsre/v1/receipt-recovery/status");
            if (($GLOBALS["case"]["unsafe"] ?? "") === "query") return home_url("/wp-json/" . $suffix . "?x=1");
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
        $canonical = $GLOBALS["case"]["canonical"] ?? $scope["path"];
        return $mode === "held" ? $held : ["mode" => $mode, "scope" => $scope,
            "id" => ($GLOBALS["case"]["id"] ?? INDIA_OFFPLAN_PAGE_ID),
            "canonical" => $mode !== "live" ? "" : home_url($canonical)];
    }
    function offplan_india_binding($scope, $held) { return offplan_country_binding($scope, $held); }
    function offplan_india_source() { return ($GLOBALS["case"]["missing"] ?? "") === "source" ? null : "<form></form>"; }
    function offplan_country_rest_suffix($path, $phase) { return "/offplan-country/" . trim($path, "/") . "/" . $phase; }
    function offplan_presentation_locale($binding, $request) { return "en"; }
    function offplan_variant_files($locale) { return $locale === "hi-IN" ? ["hi-IN/lead.js", "consent-bridge.js"] : []; }
    function measurement_public_configuration() {
        if (!($GLOBALS["case"]["measurement"] ?? true)) return owned_parent_google_off();
        return array_replace(owned_parent_google_off(), ["enabled" => true, "analytics_enabled" => true, "advertising_enabled" => true,
            "runtime_endpoint" => rest_url("bsre/v1/measurement/runtime"), "status_endpoint" => rest_url("bsre/v1/measurement/status")]);
    }
    function india_offplan_google_for_binding($scope, $binding, $interactive) {
        return $interactive ? measurement_public_configuration() + ["offplan_india_bound" => true] : owned_parent_google_off();
    }
    function offplan_country_ad_configuration($path) { return owned_parent_google_off(); }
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
    if ($path === INDIA_OFFPLAN_PAGE_PATH) $scope["india_preview_only"] = $case["preview_target"] ?? false;
    if ($country) $scope["country_alias"] = $locale;
    $document = owned_parent_document($scope);
    $headers = [];
    $protected = owned_parent_send_headers($document);
    $html = $protected ? render_frontend_scripts($document["lead"], $document["google"], $document["nonce"],
        $document["full_assets"], $locale, $path === INDIA_OFFPLAN_PAGE_PATH, $country) : "";
    echo json_encode(["headers" => $headers, "html" => $html, "recovery" => $document["receipt_recovery"],
        "proofs" => $proofs, "traversal" => owned_parent_asset("../en-IN/lead-india-receipt-recovery.js")], JSON_THROW_ON_ERROR);
}
`;

function runPhp(args) {
  const result = spawnSync(php, ['-n', ...args], {encoding: 'utf8', timeout: 10000});
  assert.ifError(result.error);
  assert.equal(result.status, 0, result.stderr || result.stdout);
  return result.stdout;
}

test('exact India mount lints and preserves native scope, consent and headers', {
  skip: input ? false : 'Set BSRE_INDIA_RECEIPT_MOUNT_INPUT_DIR to the exact prior paid-locale review includes and configure PHP CLI.',
}, async t => {
  const baseline = {parent: readFileSync(join(input, 'parent-isolation.php')),
    presentation: readFileSync(join(input, 'presentation.php'))};
  const candidate = buildIndiaReceiptMountCandidate(baseline);
  assert.throws(() => buildIndiaReceiptMountCandidate({...baseline, parent: candidate.parent}),
    /PREIMAGE_MISMATCH parent-isolation\.php/);
  assert.throws(() => buildIndiaReceiptMountCandidate({...baseline, presentation: candidate.presentation}),
    /PREIMAGE_MISMATCH presentation\.php/);

  const root = mkdtempSync(join(tmpdir(), 'bsre-india-receipt-mount-'));
  const paths = [];
  const dirs = [];
  function dir(path) { mkdirSync(join(root, path)); dirs.push(path); }
  function store(path, bytes) { writeFileSync(join(root, path), bytes); paths.push(path); }
  const normalizeNonce = value => value.replace(/(?:nonce-|nonce=")[a-f0-9]{48}/g, '<nonce>');
  const config = {path: india, flag: true};
  const cases = [
    ['exact live India with both native measurement purposes', config, true],
    ['exact live India with native measurement off', {...config, measurement: false}, true],
    ['flag absent', {path: india}],
    ['flag string', {...config, flag: 'true'}],
    ['missing REST hook', {...config, missing: 'hook'}],
    ['missing REST loader callable', {...config, missing: 'loader'}],
    ['missing capture callable', {...config, missing: 'capture'}],
    ['missing page-proof callable', {...config, missing: 'page_proof'}],
    ['invalid page proof', {...config, invalid_proof: true}],
    ['invalid protected India source', {...config, missing: 'source'}],
    ['foreign recovery endpoint', {...config, unsafe: 'host'}],
    ['substituted recovery endpoint', {...config, unsafe: 'path'}],
    ['query-bearing recovery endpoint', {...config, unsafe: 'query'}],
    ['foreign plugin asset base', {...config, unsafe: 'asset'}],
    ['different native page ID', {...config, id: 26866}],
    ['changed canonical URL', {...config, canonical: '/unrelated/'}],
    ['held native binding', {...config, mode: 'held'}],
    ['authorized draft preview', {...config, mode: 'preview', preview_target: true}],
    ['preview target never becomes live recovery', {...config, preview_target: true}],
    ['generic intake unavailable', {...config, ready: false}],
    ['UAE recovery unchanged', {...config, path: '/enquire/off-plan/'}],
    ['Hindi India unchanged', {...config, path: '/off-plan-dubai-hi-in/', locale: 'hi-IN', country: true}],
    ['resale unchanged', {...config, path: '/enquire/resale/'}],
    ['missing dedicated India script', config],
  ];
  try {
    for (const path of ['includes', 'assets', 'assets/en-IN', 'templates', 'templates/source']) dir(path);
    store('includes/parent-isolation.php', candidate.parent);
    store('includes/presentation.php', candidate.presentation);
    store('includes/parent-isolation-baseline.php', baseline.parent);
    store('includes/presentation-baseline.php', baseline.presentation);
    for (const name of ['offplan-india', 'offplan-country-pages', 'offplan-india-measurement', 'offplan-locale', 'offplan-variant']) {
      store('includes/' + name + '.php', '<?php');
    }
    for (const name of ['off-plan', 'resale']) store('templates/source/' + name + '.html', '<p>Fixture</p>');
    store('assets/lead-receipt-recovery.js', '/* Fixture UAE asset. */');
    const indiaAsset = 'assets/en-IN/lead-india-receipt-recovery.js';
    store(indiaAsset, '/* Fixture India asset. */');
    store('fixture.php', '<?php\n' + fixture);
    for (const member of ['parent-isolation.php', 'presentation.php']) {
      assert.match(runPhp(['-l', join(root, 'includes', member)]), /No syntax errors detected/);
    }
    for (const [name, scenario, active = false] of cases) await t.test(name, () => {
      if (name === 'missing dedicated India script') {
        unlinkSync(join(root, indiaAsset));
        paths.splice(paths.indexOf(indiaAsset), 1);
      }
      const args = [join(root, 'fixture.php'), root, JSON.stringify(scenario)];
      const result = JSON.parse(runPhp(args));
      const original = JSON.parse(runPhp([...args, 'baseline']));
      const endpoints = ['proof', 'status'].map(op => origin + '/wp-json/bsre/v1/india/receipt-recovery/' + op);
      assert.deepEqual(result.recovery, active ? endpoints : original.recovery);
      assert.equal(result.traversal, '');
      assert.equal(result.proofs, active || scenario.invalid_proof ? 1 : 0);
      assert.equal(result.html.includes('"indiaReceiptRecovery":true'), active);
      assert.equal(result.html.includes('"indiaReceiptPageProof":"1800000000.' + 'a'.repeat(64) + '"'), active);
      assert.equal(result.html.includes('/en-IN/lead-india-receipt-recovery.js?'), active);
      const normalizedHeaders = result.headers.map(line => normalizeNonce(line.replace(endpoints.join(' ') + ' ', '')));
      assert.deepEqual(normalizedHeaders, original.headers.map(normalizeNonce));
      if (active) {
        assert.ok(result.headers.includes('Referrer-Policy: no-referrer'));
        const policy = result.headers.find(line => line.startsWith('Content-Security-Policy:'));
        const connections = policy.split('; ').find(value => value.startsWith('connect-src ')).split(' ');
        assert.deepEqual(connections.filter(url => url.includes('/receipt-recovery/')), endpoints);
      }
      const normalizedHtml = normalizeNonce(result.html.replace('/en-IN/lead-india-receipt-recovery.js?', '/en-IN/lead.js?')
        .replace(/,"indiaReceiptRecovery":true,"indiaReceiptPageProof":"[0-9]+\.[a-f0-9]{64}"/, ''));
      assert.equal(normalizedHtml, normalizeNonce(original.html));
    });
  } finally {
    for (const path of paths) unlinkSync(join(root, path));
    for (const path of dirs.reverse()) rmdirSync(join(root, path));
    rmdirSync(root);
  }
});
