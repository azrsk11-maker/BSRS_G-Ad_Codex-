"""Build a reversible retention admission review from the exact WordPress archive."""

from argparse import ArgumentParser
from base64 import b64decode, b64encode
from hashlib import sha256
import io
import json
from pathlib import Path, PurePosixPath
import stat
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


HERE = Path(__file__).resolve().parent
PREFIX = "bsre-enquiries/"
ARCHIVE_SHA = "8d79dc4e8c3a2b831d40ce46690ce2e2339bc1803068d046402153ea203abbea"
PINS = {
    "bsre-enquiries.php": "0692722c8039f233284bea74c5ea76bf86c4ea2ea4eb1eb08bcc24f209f96b1f",
    "includes/consent.php": "dd882c372f76241d3d6dda7f9346e197f4f621e3421aff41c89881db426903af",
    "includes/consent-store.php": "12d7da50d2811a637ef24f9d8b1da620550fb8f0f7d6afa4e883c97a0bcc340f",
    "includes/offplan-country-advertising.php": "bbdf477b9d282ecdfcb7334ad8573356a516cb21117729c3f6ff4ea15da76f81",
    "includes/offplan-country-transport.php": "d5d7c700439e0614b1bfbde94d4772be957e6249cf2226f9c3b35c1c757a9eed",
    "includes/parent-isolation.php": "f2980805e16babaa4df2250e26768e03128e1fc23c7af78b96993b73db6a876e",
    "includes/presentation.php": "a32c0bdbe77b475f5267c148456b0789e328ea85541ddfc4e7c4fff677cc785a",
}
CLIENT = (
    "assets/wordpress.js", "assets/lead.js",
    *(f"assets/{locale}/lead.js" for locale in ("ar-AE", "de-DE", "en-IN", "fr-FR", "hi-IN", "zh-Hant-TW")),
)
CRYPTO_SHA = "c4ad3ed68da65ee33445274cd995fb658923a5f22aef663a2352dcd699780988"
STATUS_SHA = "dc4d07d6adc573c0a6a88013cb91cdb3babdd06ad3a3cb3a6da9761b013496e1"
CAPTURE_PARAMETER = ", ?array $admission = null"


def need(condition, code):
    if not condition:
        raise ValueError(code)


def digest(raw):
    return sha256(raw).hexdigest()


def edit(source, before, after, count=1):
    need(source.count(before) == count, "ARCHIVE_ADMISSION_ANCHOR_CHANGED")
    return source.replace(before, after)


def base(source):
    source = edit(source, "require_once __DIR__ . '/includes/protocol.php';",
                  "require_once __DIR__ . '/includes/protocol.php';\n"
                  "require_once __DIR__ . '/includes/retention-admission-archive.php';")
    source = edit(source, "return response(200, ['csrf_token' =>", "return response(200, archive_admission_context(['csrf_token' =>")
    source = edit(source, "'measurement' => $measurement]);", "'measurement' => $measurement]));")
    source = edit(source, "    $capture = consent_stage_submission($raw, consent_request_is_retry($request), null, $request->get_header('x-bsre-consent-decision'));",
                  "    $admission = archive_admission_enabled()\n"
                  "        ? archive_admission_input($request, $session, json_decode($raw)->request_id) : null;\n"
                  "    $capture = consent_stage_submission($raw, consent_request_is_retry($request), null,\n"
                  "        $request->get_header('x-bsre-consent-decision'), null, $admission);")
    source = edit(source, "    return relay_accepted_enquiry($raw, $capture);",
                  "    if (archive_admission_enabled() && !$capture['recorded']) return reply(503, 'ADMISSION_UNCONFIRMED', true);\n"
                  "    return relay_accepted_enquiry($raw, $capture, false, null, $admission);")
    source = edit(source, "?callable $scoped_link = null):", f"?callable $scoped_link = null{CAPTURE_PARAMETER}):")
    source = edit(source, "envelope($raw, BSRE_LEAD_HMAC_SECRET, (int) floor(microtime(true) * 1000))",
                  "archive_admission_wire($raw, $admission)")
    return edit(source, "    register_rest_route('bsre/v1', '/lead',",
                "    if (archive_admission_enabled()) {\n"
                "        register_rest_route('bsre/v1', '/admission', ['methods' => 'POST', 'permission_callback' => '__return_true',\n"
                "            'callback' => static fn ($request) => archive_admission_issue($request, COOKIE, wp_salt('auth'))]);\n"
                "    }\n"
                "    register_rest_route('bsre/v1', '/lead',")


def consent(source):
    source = edit(source, "?string $denied_capture_key = null):", f"?string $denied_capture_key = null{CAPTURE_PARAMETER}):")
    return edit(source, "'uncertain' => $retry ? 1 : 0] + $clicks);",
                "'uncertain' => $retry ? 1 : 0] + $clicks + ['_retention_admission' => $admission]);")


def consent_store(source):
    line = "            $this->query($this->db->prepare(\"INSERT IGNORE INTO {$this->captures}"
    return edit(source, line,
                "            if (archive_admission_enabled()) {\n"
                "                $existing = $this->row($this->db->prepare(\"SELECT * FROM {$this->captures} WHERE request_id=%s FOR UPDATE\", $capture['request_id']));\n"
                "                if ($existing) {\n"
                "                    if (!hash_equals($existing['fingerprint'], $capture['fingerprint'])) throw new \\DomainException('REQUEST_ID_CONFLICT');\n"
                "                    return $existing;\n"
                "                }\n"
                "                archive_admission_require_new_capture($capture);\n"
                "            }\n" + line)


def country_advertising(source):
    source = edit(source, "array $state, string $path): array {", f"array $state, string $path{CAPTURE_PARAMETER}): array {{")
    return edit(source, "] + consent_capture_clicks($payload, false, time()));",
                "] + consent_capture_clicks($payload, false, time()) + ['_retention_admission' => $admission]);")


def country_transport(source):
    source = edit(source, "return response(200, $data);", "return response(200, archive_admission_context($data));")
    source = edit(source, "    $retry = consent_request_is_retry($request);",
                  "    $retry = consent_request_is_retry($request);\n"
                  "    $admission = archive_admission_input($request, $session, $payload->request_id, $path);")
    source = edit(source, "offplan_country_ad_stage($raw, $payload, $choice, $path)",
                  "offplan_country_ad_stage($raw, $payload, $choice, $path, $admission)")
    source = edit(source, "consent_stage_submission($raw, $retry, null, null, $key)",
                  "consent_stage_submission($raw, $retry, null, null, $key, $admission)", 2)
    source = edit(source, "offplan_country_ad_link($stored, $receipt, $body, $path, $release));",
                  "offplan_country_ad_link($stored, $receipt, $body, $path, $release), $admission);")
    source = edit(source, "        return response(200, ['accepted' => true, 'lead_id' => $row['lead_id']",
                  "        if (!archive_admission_local_receipt_current($row)) return reply(503, 'ACCEPTANCE_UNCERTAIN_RETRY_SAME_ID', true);\n"
                  "        return response(200, ['accepted' => true, 'lead_id' => $row['lead_id']")
    source = edit(source, "relay_accepted_enquiry($raw, $capture, true);",
                  "relay_accepted_enquiry($raw, $capture, true, null, $admission);")
    return edit(source, "        register_rest_route('bsre/v1', offplan_country_rest_suffix($path, 'lead'),",
                "        if (archive_admission_enabled()) {\n"
                "            register_rest_route('bsre/v1', offplan_country_rest_suffix($path, 'admission'), ['methods' => 'POST', 'permission_callback' => '__return_true',\n"
                "                'callback' => static fn ($request) => offplan_country_transport_guard($request, $path, 'admission')\n"
                "                    ?? archive_admission_issue($request, OFFPLAN_COUNTRY_COOKIE, offplan_country_csrf_salt($path), $path)]);\n"
                "        }\n"
                "        register_rest_route('bsre/v1', offplan_country_rest_suffix($path, 'lead'),")


def parent_isolation(source):
    interactive = "            $interactive = $lead['contextEndpoint'] !== '' && $lead['leadEndpoint'] !== '';"
    source = edit(source, interactive, interactive + "\n"
                  "            if ($interactive && archive_admission_enabled()) {\n"
                  "                $admission = $country ? offplan_country_rest_suffix($scope['path'], 'admission') : '/admission';\n"
                  "                $lead['admissionEndpoint'] = owned_parent_url(rest_url('bsre/v1' . $admission), '/wp-json/bsre/v1' . $admission);\n"
                  "                $interactive = $lead['admissionEndpoint'] !== '';\n"
                  "            }")
    return edit(source, "    foreach (['contextEndpoint', 'leadEndpoint'] as $key) {",
                "    foreach (['contextEndpoint', 'leadEndpoint', 'admissionEndpoint'] as $key) {")


def presentation(source):
    line = next(line for line in source.splitlines() if "foreach ($names as $asset) $html" in line)
    tag = edit(line, "    foreach ($names as $asset) $html", "        $html")
    tag = edit(tag, "'?ver=' . PLUGIN_VERSION", "'?ver=' . $version")
    return edit(source, line,
                "    foreach ($names as $asset) {\n"
                "        $version = in_array(basename($asset), ['lead.js', 'wordpress.js'], true)\n"
                "            ? PLUGIN_VERSION . '-admission-1' : PLUGIN_VERSION;\n"
                + tag + "\n    }")


SERVER_EDITORS = {
    "bsre-enquiries.php": base,
    "includes/consent.php": consent,
    "includes/consent-store.php": consent_store,
    "includes/offplan-country-advertising.php": country_advertising,
    "includes/offplan-country-transport.php": country_transport,
    "includes/parent-isolation.php": parent_isolation,
    "includes/presentation.php": presentation,
}


def archive_members(raw):
    need(digest(raw) == ARCHIVE_SHA, "ARCHIVE_ADMISSION_PREIMAGE_CHANGED")
    with ZipFile(io.BytesIO(raw)) as archive:
        entries = archive.infolist()
        need(len(entries) == len({entry.filename for entry in entries}) == 62, "ARCHIVE_ADMISSION_ROSTER_CHANGED")
        result = {}
        for entry in entries:
            path = PurePosixPath(entry.filename)
            mode = entry.external_attr >> 16
            need(entry.filename.startswith(PREFIX) and ".." not in path.parts and "\\" not in entry.filename
                 and not entry.is_dir() and not stat.S_ISLNK(mode), "ARCHIVE_ADMISSION_PATH_UNSAFE")
            result[entry.filename.removeprefix(PREFIX)] = archive.read(entry)
        return result


def server_overlay(original):
    result = {}
    for name, transform in SERVER_EDITORS.items():
        raw = original[name]
        need(digest(raw) == PINS[name], "ARCHIVE_ADMISSION_MEMBER_CHANGED")
        edited = transform(raw.decode("utf-8").replace("\r\n", "\n")).encode("utf-8")
        result[name] = edited.replace(b"\n", b"\r\n") if raw.count(b"\r\n") == raw.count(b"\n") else edited
    crypto = (HERE / "retention-admission.php").read_bytes()
    status = (HERE / "receipt-status.php").read_bytes()
    need(digest(crypto) == CRYPTO_SHA and digest(status) == STATUS_SHA, "ARCHIVE_ADMISSION_DEPENDENCY_CHANGED")
    code = crypto.decode("utf-8").replace("\r\n", "\n")
    prefix, separator, _ = code.partition("/** Runs inside the capture transaction")
    need(separator, "ARCHIVE_ADMISSION_CRYPTO_BOUNDARY_CHANGED")
    start = prefix.index("const CONTRACT")
    constants, types = prefix[start:].split("final class Runtime", 1)
    api = types.split("function descriptor", 1)[1]
    result["includes/retention-admission-crypto.php"] = (prefix[:prefix.index("use BSRE")] + constants + "function descriptor" + api).encode("utf-8")
    result["includes/retention-admission-status.php"] = status
    result["includes/retention-admission-archive.php"] = (HERE / "archive-admission-runtime.php").read_bytes()
    return result


def client_overlay(original):
    program = """
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
const {transformArchiveAdmissionClient} = await import(pathToFileURL(process.argv[1]).href);
const input = JSON.parse(readFileSync(0, 'utf8'));
console.log(JSON.stringify(Object.fromEntries(Object.entries(input).map(([name, raw]) =>
    [name, transformArchiveAdmissionClient(name, Buffer.from(raw, 'base64')).toString('base64')]))));
"""
    process = subprocess.run(["node", "--input-type=module", "--eval", program, str(HERE / "archive-admission-client.mjs")],
                             input=json.dumps({name: b64encode(original[name]).decode("ascii") for name in CLIENT}),
                             capture_output=True, text=True, check=True, timeout=20)
    result = {name: b64decode(value, validate=True) for name, value in json.loads(process.stdout).items()}
    need(set(result) == set(CLIENT), "ARCHIVE_ADMISSION_CLIENT_ROSTER_CHANGED")
    return result


def archive_bytes(members):
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        for name, body in sorted(members.items()):
            info = ZipInfo(PREFIX + name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(info, body, compress_type=ZIP_DEFLATED)
    return buffer.getvalue()


def build(raw):
    original = archive_members(raw)
    changed = server_overlay(original) | client_overlay(original)
    need(all(name not in original or original[name] != bytes_ for name, bytes_ in changed.items()),
         "ARCHIVE_ADMISSION_EMPTY_CHANGE")
    forward = archive_bytes(original | changed)
    manifest = {
        "schema": "bsre-private-archive-admission-review-v1",
        "deployment_authorized": False,
        "installable": False,
        "forward_sha256": digest(forward),
        "rollback_sha256": digest(raw),
        "forward_members": {name: digest(body) for name, body in sorted((original | changed).items())},
        "changed_or_added": {name: {"before": digest(original[name]) if name in original else None,
                                   "after": digest(value)} for name, value in sorted(changed.items())},
    }
    return {"forward.private.zip": forward, "rollback.private.zip": raw,
            "MANIFEST.json": (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode("utf-8")}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    outputs = build(args.archive.read_bytes())
    if args.verify:
        need({path.name for path in args.output.iterdir()} == set(outputs), "ARCHIVE_ADMISSION_OUTPUT_ROSTER_CHANGED")
        need(all((args.output / name).read_bytes() == body for name, body in outputs.items()), "ARCHIVE_ADMISSION_OUTPUT_CHANGED")
    else:
        args.output.mkdir()
        for name, body in outputs.items():
            with (args.output / name).open("xb") as stream:
                stream.write(body)
    print(json.dumps({name: digest(body) for name, body in outputs.items()}))


if __name__ == "__main__":
    main()
