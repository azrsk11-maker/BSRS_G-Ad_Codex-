"""Build an unpublished, intake-only add-on against exact native draft captures."""
from pathlib import Path
from hashlib import sha256
from html.parser import HTMLParser
from argparse import ArgumentParser
from zipfile import ZipFile, ZIP_DEFLATED, ZipInfo
import json
import re
from german import translate_body

BASE_SHA = '719c95a9001bda8092f967efe4f2ca7d5d7ea6ee539d56df0ac6348fdf9cced9'
EXPECTED = {'en': (26943, 'off-plan-dubai-en', 'Off-plan | Shared English (DE/FR/TW)'),
            'de': (26945, 'off-plan-dubai-de-de', 'Off-plan | German (DE)')}

def digest(b): return sha256(b).hexdigest()

class CheckHTML(HTMLParser):
    def __init__(self):
        super().__init__(); self.fields={}; self.ids=set()
    def handle_starttag(self, tag, attrs):
        if tag in {'script', 'iframe', 'object', 'embed', 'base', 'form', 'link'}:
            raise ValueError('Unexpected active source markup')
        if any(k.lower().startswith('on') or k.lower() in {'style', 'srcdoc'} for k,v in attrs):
            raise ValueError('Unexpected inline execution/style attribute')
        a=dict(attrs)
        if a.get('id'):
            if a['id'] in self.ids: raise ValueError('Duplicate field/section identity')
            self.ids.add(a['id'])
        if tag in {'input','select','textarea'}:
            name=a.get('name')
            if not name or name in self.fields: raise ValueError('Duplicate or missing form field')
            self.fields[name]=a
            if a.get('value') or 'checked' in a: raise ValueError('Captured form contains prefilled data or permission')
        for name in ('href','src'):
            if a.get(name) and not (a[name].startswith('#') or a[name].startswith('https://blackswanrealestate.ae/')):
                raise ValueError('Unexpected external destination')
    def contract(self):
        required={'name','phone','country','area','budget','property_type','timeline','contact_consent'}
        optional={'email','funding','property_details','website','marketing_consent'}
        if set(self.fields)!=required|optional: raise ValueError('Form field contract changed')
        if {k for k,a in self.fields.items() if 'required' in a}!=required: raise ValueError('Required/optional choices changed')
        if self.fields['contact_consent'].get('type')!='checkbox' or self.fields['marketing_consent'].get('type')!='checkbox':
            raise ValueError('Consent controls changed')

def template(body, font_css='', locale='en'):
    if locale not in EXPECTED: raise ValueError('Unsupported form language')
    if locale == 'de': body = translate_body(body)
    parser=CheckHTML();parser.feed(body);parser.contract()
    if re.search(r'@import|url\s*\(|expression\s*\(', body, re.I): raise ValueError('Unexpected external CSS')
    body = body.replace('<!-- wp:html -->', '').replace('<!-- /wp:html -->', '').strip()
    start = '<div class="bsl-form-preview" role="form" aria-labelledby="enquiry-title" lang="' + locale + '">'
    end = '<p class="status" data-bsre-status="" role="status" aria-live="polite" hidden=""></p></div>'
    if body.count(start) != 1 or body.count(end) != 1 or body.count('<style>') != 1:
        raise ValueError('Native form markers do not match the captured layout')
    body = body.replace(start, '<form class="bsl-form-preview" data-native-form aria-labelledby="enquiry-title" lang="' + locale + '" autocomplete="off" method="post" action="#">')
    noscript = 'Zum Senden dieser Anfrage ist JavaScript erforderlich. Bitte rufen Sie Black Swan Real Estate an.' if locale == 'de' else 'JavaScript is required to send this enquiry. Please call Black Swan Real Estate.'
    body = body.replace(end, '<p class="status" data-bsre-status role="status" aria-live="polite" tabindex="-1" hidden></p><noscript><p>' + noscript + '</p></noscript></form>')
    body = body.replace('type="button" disabled aria-describedby="bsl-preview-notice"', 'type="submit" disabled')
    body, count = re.subn(r'<p class="bsl-preview-notice" id="bsl-preview-notice">[^<]*</p>', '%%DRAFT_NOTICE%%', body)
    if count != 1: raise ValueError('Missing original draft notice')
    extra = 'body{margin:0;background:#fff} .bsl-brand{padding:24px 28px;border-bottom:1px solid #e4e4e4;display:flex;justify-content:space-between;align-items:center;gap:20px;max-width:1180px;margin:auto;font-family:"Plus Jakarta Sans",Arial,sans-serif}.bsl-brand img{width:160px;height:auto}.bsl-brand a{color:#161515;text-decoration:none}.bsl-brand .bsl-contact{padding:10px 18px;border:1px solid #c89116;border-radius:26px;font-size:14px}.bsre-theme-landing .status{margin:20px 0;padding:16px;border-radius:8px;background:#f7f7f5;font-size:14px}.bsre-theme-landing .status[data-state="error"]{border-left:3px solid #a32d28}.bsre-theme-landing .status[data-state="success"]{border-left:3px solid #346849}.bsre-theme-landing .bsl-enquiry-card form{margin:0}@media(max-width:650px){.bsl-brand{padding:18px 20px}.bsl-brand img{width:125px}.bsl-brand .bsl-contact{font-size:12px;padding:9px 12px}}'
    body = body.replace('</style>', extra + font_css + '</style>').replace('<style>', '<style nonce="%%NONCE%%">')
    header = '<header class="bsl-brand"><a href="https://blackswanrealestate.ae/" aria-label="Black Swan Real Estate homepage"><img src="https://blackswanrealestate.ae/wp-content/uploads/2024/01/Black-Swan-1.png" width="500" height="214" alt="Black Swan Real Estate"></a><a class="bsl-contact" href="tel:+971506878663">+971 50 687 8663</a></header>'
    return body.replace('<div class="bsre-theme-landing"', header + '<div class="bsre-theme-landing"', 1).encode('utf-8')

def build(capture, base, output, font_assets):
    if digest(base.read_bytes()) != BASE_SHA: raise ValueError('Installed preimage archive differs')
    data = json.loads(capture.read_text(encoding='utf-8-sig'))
    rows = data.get('pages', [])
    if len(rows) != 2 or {r['locale'] for r in rows} != set(EXPECTED): raise ValueError('Expected exactly two native pages')
    files, manifest = {}, {}
    fonts=json.loads((font_assets/'MANIFEST.json').read_text(encoding='utf-8'))
    expected={'eb-garamond-latin.woff2','plus-jakarta-latin.woff2','EB-Garamond-OFL.txt','Plus-Jakarta-Sans-OFL.txt'}
    if set(fonts)!=expected: raise ValueError('Unexpected font asset set')
    for name,pin in fonts.items():
        b=(font_assets/name).read_bytes()
        if digest(b)!=pin['sha256'] or len(b)!=pin['bytes']: raise ValueError('Font asset hash/size mismatch')
        files['fonts/'+name]=b
    files['fonts/MANIFEST.json']=(json.dumps(fonts,indent=2)+'\n').encode('utf-8')
    font_css='@font-face{font-family:"EB Garamond";font-style:normal;font-weight:600;font-display:swap;src:url("%%BASE%%fonts/eb-garamond-latin.woff2") format("woff2")}@font-face{font-family:"Plus Jakarta Sans";font-style:normal;font-weight:200 800;font-display:swap;src:url("%%BASE%%fonts/plus-jakarta-latin.woff2") format("woff2")}'
    for row in rows:
        key = row['locale']; id, slug, campaign = EXPECTED[key]
        if (row['id'], row['slug'], row['status']) != (id, slug, 'draft'): raise ValueError('Native identity/status mismatch')
        content = template(row['body'], font_css, key)
        manifest[key] = {'id':id, 'slug':slug, 'campaign':campaign, 'source_sha256':digest(row['body'].encode('utf-8')), 'template_sha256':digest(content)}
        files['pages/' + key + '.html'] = content
    files['native-pages.json'] = (json.dumps(manifest, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    for name in ('native-forms.php', 'native-form.js'): files[name] = Path(__file__).with_name(name).read_bytes()
    output.mkdir(parents=True, exist_ok=True)
    plugin = output/'bsre-native-forms'; plugin.mkdir(exist_ok=True)
    for name, content in files.items():
        target = plugin/name; target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(content)
    archive = output/'bsre-native-forms-0.1.0-REVIEW.zip'
    with ZipFile(archive, 'w', ZIP_DEFLATED) as z:
        for name, content in sorted(files.items()):
            info = ZipInfo('bsre-native-forms/' + name, (2026,12,9,0,0,0)); info.compress_type = ZIP_DEFLATED; z.writestr(info, content)
    report = {'schema':'bsre.native-forms-review.v1', 'base_version':'0.2.12', 'base_sha256':BASE_SHA,
              'archive_sha256':digest(archive.read_bytes()), 'files':{n:digest(b) for n,b in sorted(files.items())},
              'native_pages':manifest, 'production_changed':False, 'deployment_authorized':False,
              'measurement_enabled':False, 'campaign_changes':False}
    (output/'MANIFEST.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8',newline='\n')
    print(json.dumps({'members':len(files),'archive_sha256':report['archive_sha256'],'deployment_authorized':False}))

if __name__ == '__main__':
    p=ArgumentParser(description=__doc__);p.add_argument('capture',type=Path);p.add_argument('base',type=Path);p.add_argument('output',type=Path);p.add_argument('--font-assets',type=Path,required=True)
    a=p.parse_args();build(a.capture,a.base,a.output,a.font_assets)
