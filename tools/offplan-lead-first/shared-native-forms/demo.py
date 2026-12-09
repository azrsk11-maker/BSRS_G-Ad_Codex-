"""Loopback-only synthetic review. Never forwards, emails or stores real leads."""
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from hashlib import sha256
from argparse import ArgumentParser
from uuid import uuid4
import json, time

def serve(root, port):
    manifest=json.loads((root/'native-pages.json').read_text(encoding='utf-8'))
    receipts={}
    class Review(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def send(self,status,body,kind='application/json'):
            self.send_response(status);self.send_header('Content-Type',kind+'; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Referrer-Policy','no-referrer');self.end_headers();self.wfile.write(body)
        def result(self,status,data):self.send(status,json.dumps(data).encode())
        def do_GET(self):
            if self.path=='/native-form.js':return self.send(200,(root/'native-form.js').read_bytes(),'text/javascript')
            if self.path in ['/fonts/eb-garamond-latin.woff2','/fonts/plus-jakarta-latin.woff2']:return self.send(200,(root/self.path.lstrip('/')).read_bytes(),'font/woff2')
            key=self.path.strip('/')
            if key not in manifest:return self.result(404,{'accepted':False})
            nonce=uuid4().hex
            notice = '<p class="bsl-preview-notice"><strong>LOKALE VORSCHAU — NUR TESTDATEN.</strong> Diese Vorschau versendet keine E-Mails oder echten Anfragen. Verwenden Sie einen Namen, der mit TEST beginnt.</p>' if key == 'de' else '<p class="bsl-preview-notice"><strong>LOCAL REVIEW — SYNTHETIC DATA ONLY.</strong> This demo sends no email or live lead. Use a name starting with TEST.</p>'
            template=(root/'pages'/(key+'.html')).read_text(encoding='utf-8').replace('%%NONCE%%',nonce).replace('%%BASE%%','/').replace('%%DRAFT_NOTICE%%',notice)
            origin='http://127.0.0.1:'+str(self.server.server_port)
            config={'mode':'isolated-demo','context':origin+'/api/'+key+'/context','lead':origin+'/api/'+key+'/lead','campaign':manifest[key]['campaign']}
            page='<!doctype html><html lang="'+key+'"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>LOCAL REVIEW · '+key.upper()+' · Black Swan</title></head><body>'+template+'<script type="application/json" id="bsre-native-config">'+json.dumps(config)+'</script><script src="/native-form.js" defer></script></body></html>'
            return self.send(200,page.encode(),'text/html')
        def do_POST(self):
            if self.headers.get('Origin')!='http://127.0.0.1:'+str(self.server.server_port):return self.result(403,{'accepted':False})
            route=self.path.strip('/').split('/')
            if len(route)!=3 or route[0]!='api' or route[1] not in manifest:return self.result(404,{'accepted':False})
            size=int(self.headers.get('Content-Length','0'))
            if size>18000:return self.result(413,{'accepted':False})
            raw=self.rfile.read(size)
            if route[2]=='context':return self.result(200,{'csrf_token':str(int(time.time()))+'.'+'a'*64,'expires_in':7200,'minimum_delay_ms':2100,'measurement_eligible':False})
            try:p=json.loads(raw)
            except Exception:return self.result(400,{'accepted':False,'code':'VALIDATION_FAILED'})
            if not str(p.get('name','')).startswith('TEST') or p.get('contact_consent') is not True or not all(p.get(k) for k in ['phone','country','area','budget','property_type','timeline']):return self.result(400,{'accepted':False,'code':'VALIDATION_FAILED'})
            id=p.get('request_id');fingerprint=sha256(raw).hexdigest()
            if id in receipts and receipts[id][0]!=fingerprint:return self.result(409,{'accepted':False,'code':'REQUEST_ID_CONFLICT'})
            if id not in receipts:receipts[id]=(fingerprint,{'accepted':True,'lead_id':'BSRE-'+str(uuid4()),'event_id':'evt_'+str(uuid4()),'measurement_eligible':False})
            return self.result(200,receipts[id][1])
    server=ThreadingHTTPServer(('127.0.0.1',port),Review)
    print(json.dumps({'review_urls':['http://127.0.0.1:'+str(server.server_port)+'/'+key for key in manifest], 'production_requests':0}),flush=True)
    server.serve_forever()

if __name__=='__main__':
    p=ArgumentParser(description=__doc__);p.add_argument('plugin',type=Path);p.add_argument('--port',type=int,default=0);a=p.parse_args();serve(a.plugin,a.port)
