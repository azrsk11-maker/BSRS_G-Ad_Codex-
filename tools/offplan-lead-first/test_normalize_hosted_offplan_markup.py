import json
import unittest

from normalize_hosted_offplan_markup import inspect_markup


ORIGIN = "https://blackswanrealestate.ae"
CANONICAL = ORIGIN + "/enquire/off-plan/"
GERMAN = ORIGIN + "/off-plan-dubai-de-de/"
ASSET_ROOT = ORIGIN + "/wp-content/plugins/bsre-enquiries/assets/"
NATIVE_FORM = ('<form data-bsre-form data-role="off_plan" data-landing-path="/enquire/off-plan/" '
               'aria-labelledby="form-title" autocomplete="off" action="#" method="post">'
               '<input name="name"><button type="submit">Send enquiry</button></form>')


def inline_config(rest, options=None):
    values = {"contextEndpoint": ORIGIN + rest + "/context", "leadEndpoint": ORIGIN + rest + "/lead"}
    values.update(options or {})
    return (f'<script nonce="fixture">window.BSREWordPress={json.dumps(values)};'
            'window.BSRELeadConfig={endpoint:"",measurementEligible:false};</script>')


def inspect(html):
    return inspect_markup(html.encode("utf-8"))


class HostedMarkupTest(unittest.TestCase):
    def test_canonical_render_extracts_exact_record(self):
        actual = inspect('<!doctype html><html lang="en"><head>'
                         f'<link rel="canonical" href="{CANONICAL}">'
                         f'<link rel="stylesheet" href="{ASSET_ROOT}assets.css?ver=0.2.26"/>'
                         '</head><body>' + NATIVE_FORM + inline_config("/wp-json/bsre/v1") +
                         f'<script nonce="fixture" src="{ASSET_ROOT}lead.js?ver=0.2.26" defer></script>'
                         '</body></html>')
        self.assertEqual(actual, {
            "canonical_urls": [CANONICAL], "language": "en", "form_count": 1, "enabled_form_count": 1,
            "context_path": "/wp-json/bsre/v1/context", "lead_path": "/wp-json/bsre/v1/lead",
            "asset_urls": [ASSET_ROOT + "assets.css?ver=0.2.26", ASSET_ROOT + "lead.js?ver=0.2.26"],
        })

    def test_mapped_locale_keeps_scoped_endpoints_and_asset_query(self):
        rest = "/wp-json/bsre/v1/offplan-country/off-plan-dubai-de-de"
        asset = ASSET_ROOT + "de-DE/lead.js?ver=0.2.26&amp;fixture=review"
        actual = inspect('<html lang="de-DE"><head>'
                         f'<link rel="canonical" href="{GERMAN}"></head><body>' + NATIVE_FORM +
                         inline_config(rest, {"countryOffplanPath": "/off-plan-dubai-de-de/"}) +
                         f'<script src="{asset}"></script><script src="{asset}"></script>'
                         '<script src="https://other.invalid/wp-content/plugins/bsre-enquiries/assets/lead.js"></script>'
                         f'<a href="{ASSET_ROOT}unrequested.js">Link</a></body></html>')
        self.assertEqual(actual["language"], "de-DE")
        self.assertEqual(actual["canonical_urls"], [GERMAN])
        self.assertEqual(actual["context_path"], rest + "/context")
        self.assertEqual(actual["lead_path"], rest + "/lead")
        self.assertEqual(actual["asset_urls"], [asset.replace("&amp;", "&")])

    def test_preview_fieldset_does_not_count_as_enabled(self):
        preview = NATIVE_FORM.replace('><input', '><fieldset disabled><legend>Unsent draft preview</legend><input')
        preview = preview.replace('</form>', '</fieldset></form>')
        actual = inspect(preview + inline_config("/wp-json/bsre/v1", {"contextEndpoint": "", "leadEndpoint": ""}))
        self.assertEqual((actual["form_count"], actual["enabled_form_count"]), (1, 0))
        self.assertIsNone(actual["context_path"])
        self.assertIsNone(actual["lead_path"])

    def test_wrong_or_inert_forms_cannot_supply_native_identity(self):
        for document in (NATIVE_FORM.replace("data-bsre-form ", ""),
                         NATIVE_FORM.replace('data-role="off_plan"', 'data-role="resale"'),
                         '<fieldset disabled>' + NATIVE_FORM + '</fieldset>',
                         '<template>' + NATIVE_FORM + '</template>',
                         NATIVE_FORM.replace('</form>', '')):
            with self.subTest(document=document):
                actual = inspect(document)
                self.assertEqual((actual["form_count"], actual["enabled_form_count"]), (1, 0))
        actual = inspect('<form></form>' + NATIVE_FORM)
        self.assertEqual((actual["form_count"], actual["enabled_form_count"]), (2, 1))

    def test_keeps_absolute_canonical_duplicates_and_refuses_relative_canonical(self):
        canonical = f'<link rel="canonical" href="{CANONICAL}">'
        self.assertEqual(inspect(canonical * 2)["canonical_urls"], [CANONICAL, CANONICAL])
        self.assertEqual(inspect(canonical + '<link rel="canonical" href="/enquire/off-plan/">')["canonical_urls"], [])
        self.assertEqual(inspect('<link rel="canonical" href="https://other.invalid/form/">')["canonical_urls"],
                         ["https://other.invalid/form/"])

    def test_ambiguous_or_inert_config_produces_no_endpoints(self):
        config = inline_config("/wp-json/bsre/v1")
        for document in (config * 2, config.replace('nonce="fixture"', 'type="application/json"'),
                         config.replace('nonce="fixture"', 'src="https://other.invalid/config.js"'),
                         config.replace('window.BSREWordPress=', '/* window.BSREWordPress=').replace('</script>', '*/</script>'),
                         config.replace('"leadEndpoint":', '"leadEndpoint":"duplicate", "leadEndpoint":')):
            with self.subTest(document=document):
                actual = inspect(document)
                self.assertIsNone(actual["context_path"])
                self.assertIsNone(actual["lead_path"])

    def test_rejects_foreign_origin_and_decorated_rest_endpoint(self):
        for endpoint in ("https://other.invalid/wp-json/bsre/v1/context", ORIGIN + "/form/context",
                         ORIGIN + "/wp-json/bsre/v1/context?", ORIGIN + "/wp-json/bsre/v1/context#fragment"):
            with self.subTest(endpoint=endpoint):
                actual = inspect(inline_config("/wp-json/bsre/v1", {"contextEndpoint": endpoint}))
                self.assertIsNone(actual["context_path"])
                self.assertEqual(actual["lead_path"], "/wp-json/bsre/v1/lead")


if __name__ == "__main__":
    unittest.main()
