"""Derive review files for one bounded explicit-BUSY retry."""

from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile


FORWARD_SHA256 = "8d79dc4e8c3a2b831d40ce46690ce2e2339bc1803068d046402153ea203abbea"
ASSETS = ("assets/lead.js", *(f"assets/{locale}/lead.js"
                            for locale in ("ar-AE", "de-DE", "en-IN", "fr-FR", "hi-IN", "zh-Hant-TW")))
PROTOCOL = "includes/protocol.php"
PHP_MARKER = "    $code = is_object($result) ? ($result->code ?? '') : '';\n"
PHP_BUSY = """    if (is_object($result) && $code === 'BUSY'
        && ($result->accepted ?? null) === false && ($result->retryable ?? null) === true) {
        return [503, ['accepted' => false, 'code' => 'RECEIVER_BUSY_RETRY_SAME_ID', 'retryable' => true]];
    }
"""
FORM_EVENTS = """    form.addEventListener('input', meaningfulStart);
    form.addEventListener('change', meaningfulStart);
    form.addEventListener('submit', async function (event) {
      event.preventDefault();
"""
RETRY_EVENTS = """    let formRevision = 0;
    function markFormChange(event) {
      formRevision += 1;
      meaningfulStart(event);
    }
    form.addEventListener('input', markFormChange);
    form.addEventListener('change', markFormChange);
    window.addEventListener('pagehide', function () { formRevision += 1; });
    form.addEventListener('submit', async function submitEnquiry(event) {
      if (event) event.preventDefault();
"""
FETCH_MARKER = """        const response = await window.fetch(endpoint, { method: 'POST', headers: requestHeaders(retry, attemptPermission), credentials: 'same-origin', body: attemptBody, signal: controller.signal });
        const result = await response.json();
        if (!response.ok) {
"""
RETRY_SCOPE = """        const retryScope = retry ? null : {
          revision: formRevision, href: window.location.href, consent: JSON.stringify(currentSnapshot())
        };
"""
BUSY_RETRY = """          if (retryScope && response.status === 503 && result?.accepted === false &&
              result.code === 'RECEIVER_BUSY_RETRY_SAME_ID' && result.retryable === true) {
            window.clearTimeout(timeout);
            const waitStarted = Date.now();
            await new Promise(resolve => window.setTimeout(resolve, 1200));
            if (!form.isConnected || document.visibilityState !== 'visible' || document.prerendering ||
                Date.now() - waitStarted > 5000 || retryScope.revision !== formRevision ||
                retryScope.href !== window.location.href || safeEndpoint() !== endpoint ||
                retryScope.consent !== JSON.stringify(currentSnapshot())) {
              throw new Error('Automatic retry no longer applies');
            }
            // Reuse every same-page validation and the original body, consent and request ID.
            pending = false;
            return await submitEnquiry();
          }
"""


def replace_once(text, marker, replacement):
    if text.count(marker) != 1:
        raise ValueError("Unexpected exact-source marker count")
    return text.replace(marker, replacement, 1)


def patch_protocol(source):
    return replace_once(source, PHP_MARKER, PHP_MARKER + PHP_BUSY)


def patch_script(source):
    source = replace_once(source, FORM_EVENTS, RETRY_EVENTS)
    return replace_once(source, FETCH_MARKER, RETRY_SCOPE + FETCH_MARKER + BUSY_RETRY)


def digest(data):
    return sha256(data).hexdigest()


def build(source):
    if digest(source) != FORWARD_SHA256:
        raise ValueError("Expected the exact 0.2.35 forward archive")
    files, pins = {}, {}
    with ZipFile(BytesIO(source)) as archive:
        for relative in (PROTOCOL, *ASSETS):
            name = "bsre-enquiries/" + relative
            if archive.namelist().count(name) != 1:
                raise ValueError(f"Missing or duplicate release member: {relative}")
            original = archive.read(name)
            patch = patch_protocol if relative == PROTOCOL else patch_script
            changed = patch(original.decode("utf-8")).encode("utf-8")
            files[relative] = changed
            pins[relative] = {"original_sha256": digest(original), "review_sha256": digest(changed)}
    manifest = {"schema": "bsre.offplan.busy-retry-review.v1", "input_sha256": FORWARD_SHA256,
                "files": pins, "installable": False, "deployment_authorized": False}
    files["MANIFEST.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    return files


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    files = build(args.archive.read_bytes())
    if args.verify:
        observed = {path.relative_to(args.output).as_posix() for path in args.output.rglob("*") if path.is_file()}
        if observed != files.keys() or any((args.output / path).read_bytes() != data for path, data in files.items()):
            parser.exit(1, "Review files differ from the exact derivation.\n")
    else:
        args.output.mkdir()
        for path, data in files.items():
            artifact = args.output / path
            artifact.parent.mkdir(parents=True, exist_ok=True)
            artifact.write_bytes(data)
    print(json.dumps({"changed_members": len(files) - 1, "manifest_sha256": digest(files["MANIFEST.json"]),
                      "deployment_authorized": False}))


if __name__ == "__main__":
    main()
