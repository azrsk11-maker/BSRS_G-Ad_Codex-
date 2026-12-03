import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdirSync, mkdtempSync, readFileSync, rmdirSync, unlinkSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {test} from 'node:test';
import {buildUaeReceiptMountCandidate} from './build-uae-receipt-mount-candidate.mjs';

const input = process.env.BSRE_UAE_RECEIPT_MOUNT_INPUT_DIR;
const php = process.env.BSRE_UAE_RECEIPT_MOUNT_PHP || 'php';

test('rejects arbitrary source bytes without a private archive', () => {
  assert.throws(() => buildUaeReceiptMountCandidate({parent: '<?php', presentation: '<?php'}),
    /PREIMAGE_MISMATCH parent-isolation\.php/);
});

// Both real derived members run in PHP CLI. Only WordPress and its page dependencies are doubled.
const fixture = String.raw`
namespace BSRE\ReceiptRecovery {
    if ($argv[2] !== "no_sidecar") { function register_routes(): void {} }
}
namespace BSRE\Enquiries {
    define("ABSPATH", $argv[1]);
    const PLUGIN_VERSION = "fixture";
    const INDIA_OFFPLAN_PAGE_PATH = "/india/";
    $case = $argv[2];
    if ($case !== "no_flag") define("BSRE_UAE_RECEIPT_RECOVERY_REVIEW_ENABLED", $case === "string_flag" ? "true" : true);
    $slug = $case === "resale" ? "resale" : "off-plan";
    $path = "/enquire/" . $slug . "/";
    $_SERVER["REQUEST_URI"] = $path . ($case === "localized" ? "?bsre_locale=de-DE" : "");
    $site = "https://blackswanrealestate.ae";

    function is_ssl() { return false; }
    function add_action($hook, $callback, $priority) { if ($hook === "rest_api_init") throw new \RuntimeException("Mount registered REST"); }
    function has_action($hook, $callback) {
        return $GLOBALS["case"] !== "no_hook" && $hook === "rest_api_init"
            && $callback === "BSRE\\ReceiptRecovery\\register_routes" ? 0 : false;
    }
    function home_url($path) { return $GLOBALS["site"] . $path; }
    function origin($url) {
        $parts = parse_url($url);
        return ($parts["scheme"] ?? "") === "https" && !isset($parts["user"])
            ? "https://" . ($parts["host"] ?? "") : "";
    }
    function rest_url($suffix) {
        if ($suffix === "bsre/v1/receipt-recovery/status" && $GLOBALS["case"] === "unsafe_route") return "https://foreign.invalid/wp-json/" . $suffix;
        if ($suffix === "bsre/v1/receipt-recovery/proof" && $GLOBALS["case"] === "wrong_path") return home_url("/wp-json/" . $suffix . "?rest_route=wrong");
        return home_url("/wp-json/" . $suffix);
    }
    function plugin_dir_url($unused) {
        return $GLOBALS["case"] === "unsafe_asset" ? "https://foreign.invalid/assets/" : home_url("/plugins/enquiries/");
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
    function is_preview() { return $GLOBALS["case"] === "preview"; }
    function current_user_can($action, $id) { return true; }
    function get_permalink($id) { return home_url($GLOBALS["path"]); }
    function ready() { return $GLOBALS["case"] !== "not_ready"; }
    function offplan_presentation_locale($binding, $request) { return $GLOBALS["case"] === "localized" ? "de-DE" : "en"; }
    function offplan_variant_files($locale) { return $locale === "de-DE" ? ["de-DE/lead.js", "de-DE/consent-bridge.js"] : []; }
    function measurement_public_configuration() { return owned_parent_google_off(); }
    function offplan_german_withdrawal_config($scope) { return []; }
    function nocache_headers() {}
    function header($value, $replace) { $GLOBALS["headers"][] = $value; }
    function privacy_url() { return home_url("/privacy/"); }
    function esc_url($value) { return $value; }
    function esc_attr($value) { return $value; }
    function wp_json_encode($value, $flags) { return json_encode($value, $flags); }

    $suffix = ($argv[3] ?? "") === "original" ? "-original.php" : ".php";
    require $argv[1] . "/includes/parent-isolation" . $suffix;
    require $argv[1] . "/includes/presentation" . $suffix;
    $document = owned_parent_document(["kind" => "service", "slug" => $slug, "path" => $path]);
    $headers = [];
    $protected = owned_parent_send_headers($document);
    $html = $protected ? render_frontend_scripts($document["lead"], $document["google"], $document["nonce"],
        $document["full_assets"], offplan_presentation_locale([], $_SERVER["REQUEST_URI"])) : "";
    echo json_encode(["headers" => $headers, "html" => $html,
        "recovery" => $document["receipt_recovery"] ?? [], "unsafe_asset" => owned_parent_asset("../lead-receipt-recovery.js")]);
}
`;

function runPhp(args) {
  const run = spawnSync(php, ['-n', ...args], {encoding: 'utf8', timeout: 10000});
  assert.ifError(run.error);
  assert.equal(run.status, 0, run.stderr || run.stdout);
  return run.stdout;
}

test('builds, lints and exercises the two exact 0.2.35 PHP members', {
  skip: input ? false : 'Set BSRE_UAE_RECEIPT_MOUNT_INPUT_DIR to exact 0.2.35-r2 includes and configure PHP CLI.',
}, async t => {
  const parent = readFileSync(join(input, 'parent-isolation.php'));
  const presentation = readFileSync(join(input, 'presentation.php'));
  assert.throws(() => buildUaeReceiptMountCandidate({parent, presentation: "<?php\n"}), /PREIMAGE_MISMATCH presentation\.php/);
  const candidate = buildUaeReceiptMountCandidate({parent, presentation});
  const root = mkdtempSync(join(tmpdir(), 'bsre-uae-receipt-mount-'));
  const paths = [];
  const dirs = [];
  function dir(path) { mkdirSync(join(root, path)); dirs.push(path); }
  function store(path, body) { writeFileSync(join(root, path), body); paths.push(path); }
  try {
    for (const path of ['includes', 'assets', 'templates', 'templates/source']) dir(path);
    store('includes/parent-isolation.php', candidate.parent);
    store('includes/presentation.php', candidate.presentation);
    store('includes/parent-isolation-original.php', parent);
    store('includes/presentation-original.php', presentation);
    for (const name of ['offplan-india', 'offplan-country-pages', 'offplan-india-measurement', 'offplan-locale', 'offplan-variant']) {
      store('includes/' + name + '.php', '<?php');
    }
    for (const name of ['off-plan', 'resale']) store('templates/source/' + name + '.html', '<p>Fixture</p>');
    store('assets/lead-receipt-recovery.js', '/* Fixture asset prerequisite. */');
    store('fixture.php', '<?php\n' + fixture);
    for (const member of ['parent-isolation.php', 'presentation.php']) {
      assert.match(runPhp(['-l', join(root, 'includes', member)]), /No syntax errors detected/);
    }
    const checks = ['enabled', 'no_flag', 'string_flag', 'no_hook', 'no_sidecar', 'unsafe_route', 'wrong_path',
      'unsafe_asset', 'resale', 'preview', 'not_ready', 'localized', 'missing_asset'];
    for (const scenario of checks) await t.test(scenario, () => {
      if (scenario === 'missing_asset') {
        const removed = paths.indexOf('assets/lead-receipt-recovery.js');
        unlinkSync(join(root, paths[removed]));
        paths.splice(removed, 1);
      }
      const args = [join(root, 'fixture.php'), root, scenario];
      const result = JSON.parse(runPhp(args));
      const original = JSON.parse(runPhp([...args, 'original']));
      const policy = result.headers.find(line => line.startsWith('Content-Security-Policy:')) ?? '';
      const assets = [...result.html.matchAll(/ src="([^"]+)"/g)].map(match => match[1]);
      const recovery = ['proof', 'status'].map(name => 'https://blackswanrealestate.ae/wp-json/bsre/v1/receipt-recovery/' + name);
      assert.deepEqual(result.recovery, scenario === 'enabled' ? recovery : []);
      assert.equal(assets.some(path => path.includes('/lead-receipt-recovery.js?')), scenario === 'enabled');
      assert.equal(result.unsafe_asset, '');
      assert.ok(!result.html.includes('uaeReceiptRecovery'));
      assert.deepEqual([...policy.matchAll(/https:\/\/blackswanrealestate\.ae\/wp-json\/bsre\/v1\/receipt-recovery\/(?:proof|status)/g)]
        .map(match => match[0]), scenario === 'enabled' ? recovery : []);
      const normalizeNonce = value => value.replace(/(?:nonce-|nonce=")[a-f0-9]{48}/g, '<nonce>');
      const baselineHeaders = result.headers.map(line => line.replace(recovery.join(' ') + ' ', ''));
      assert.deepEqual(baselineHeaders.map(normalizeNonce), original.headers.map(normalizeNonce));
      const baselineHtml = result.html.replace('/lead-receipt-recovery.js?', '/lead.js?');
      assert.equal(normalizeNonce(baselineHtml), normalizeNonce(original.html));
      if (['no_flag', 'string_flag', 'no_hook', 'no_sidecar', 'unsafe_route', 'wrong_path', 'resale', 'missing_asset'].includes(scenario)) {
        assert.ok(assets.some(path => path.endsWith('/lead.js?ver=fixture')));
      }
      if (scenario === 'localized') assert.ok(assets.some(path => path.endsWith('/de-DE/lead.js?ver=fixture')));
    });
  } finally {
    for (const path of paths) unlinkSync(join(root, path));
    for (const path of dirs.reverse()) rmdirSync(join(root, path));
    rmdirSync(root);
  }
});
