import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import {webcrypto} from 'node:crypto';
const source=readFileSync(new URL('./native-form.js',import.meta.url),'utf8');
const good={accepted:true,lead_id:'BSRE-11111111-1111-4111-8111-111111111111',event_id:'evt_22222222-2222-4222-8222-222222222222',measurement_eligible:false};
function fixture({results=[good],valid=true,mode='live',foreign=false,measurement=false}={}){
 const handlers={},requests=[],button={disabled:true,dataset:{},textContent:'Submit enquiry'},status={dataset:{},focus(){this.focused=true;}};
 const values={name:'TEST SYNTHETIC ONLY',phone:'+971500000000',country:'Synthetic',area:'Synthetic',budget:'1000000',timeline:'In 1–3 months',property_type:'Apartment',website:''};
 const fields=Object.fromEntries(Object.entries(values).map(([k,v])=>[k,{value:v}]));fields.contact_consent={checked:true};fields.marketing_consent={checked:false};
 const form={elements:{namedItem:k=>fields[k]},querySelector:s=>s==='button[type="submit"]'?button:status,reportValidity:()=>valid,addEventListener:(n,f)=>handlers[n]=f};
 const config={mode,context:'https://blackswanrealestate.ae/context',lead:foreign?'https://example.invalid/lead':'https://blackswanrealestate.ae/lead',campaign:'Synthetic'};
 const fetch=async(url,args)=>{
  if(url.endsWith('/context'))return {ok:true,json:async()=>({csrf_token:'1790000000.'+'a'.repeat(64),expires_in:7200,minimum_delay_ms:2100,measurement_eligible:measurement})};
  requests.push({url,...args});const next=results.shift();if(next instanceof Error)throw next;if(typeof next==='function')return next();return {ok:next.status?next.status===200:true,status:next.status||200,json:async()=>next.body||next};
 };
 runInNewContext(source,{document:{querySelector:()=>form,getElementById:()=>({textContent:JSON.stringify(config)})},location:{origin:'https://blackswanrealestate.ae',hostname:'blackswanrealestate.ae'},URL,crypto:webcrypto,AbortController,Date,Promise,fetch,setTimeout:(f,ms)=>{if(ms===2100)queueMicrotask(f);return 1;},clearTimeout(){},setInterval(){}});
 return {handlers,requests,button,status,fields,submit:()=>handlers.submit?.({preventDefault(){}})};
}
async function settle(){for(let i=0;i<15;i++)await Promise.resolve();}
test('same-page durable receipt; optional marketing stays false and attribution absent',async()=>{const f=fixture();await settle();assert.equal(f.button.disabled,false);await f.submit();assert.equal(f.status.dataset.state,'success');const p=JSON.parse(f.requests[0].body);assert.equal(p.marketing_consent,false);assert.deepEqual(p.attribution,{first:null,last:null});assert.equal(f.button.disabled,true);assert.equal(f.status.focused,true);await f.submit();assert.equal(f.requests.length,1);});
test('lost acknowledgement retry reuses exact bytes and request ID',async()=>{const f=fixture({results:[new Error('lost'),good]});await settle();await f.submit();await f.submit();assert.equal(f.requests[0].body,f.requests[1].body);assert.equal(f.requests[1].headers['X-BSRE-Consent-Retry'],'1');assert.equal(f.status.dataset.state,'success');});
test('changed details after uncertain attempt are not resubmitted',async()=>{const f=fixture({results:[new Error('lost'),good]});await settle();await f.submit();f.fields.budget.value='2000000';await f.submit();assert.equal(f.requests.length,1);assert.match(f.status.textContent,/original details/);});
test('pending double click sends once',async()=>{let finish;const f=fixture({results:[()=>new Promise(r=>finish=()=>r({ok:true,status:200,json:async()=>good}))]});await settle();const first=f.submit();await f.submit();assert.equal(f.requests.length,1);finish();await first;});
test('validation rejection permits a corrected fresh request',async()=>{const f=fixture({results:[{status:400,body:{accepted:false,code:'VALIDATION_FAILED'}},good]});await settle();await f.submit();f.fields.name.value='TEST corrected';await f.submit();assert.notEqual(JSON.parse(f.requests[0].body).request_id,JSON.parse(f.requests[1].body).request_id);assert.equal(f.status.dataset.state,'success');});
test('missing durable receipt is an error, never a success',async()=>{const f=fixture({results:[{accepted:true}]});await settle();await f.submit();assert.equal(f.status.dataset.state,'error');assert.equal(f.button.disabled,false);});
test('expired context refreshes before retry without changing the request',async()=>{const f=fixture({results:[{status:403,body:{code:'CSRF_FAILED'}},good]});await settle();await f.submit();await f.submit();assert.equal(f.requests[0].body,f.requests[1].body);assert.equal(f.status.dataset.state,'success');});
test('required browser validation prevents transport',async()=>{const f=fixture({valid:false});await settle();await f.submit();assert.equal(f.requests.length,0);});
test('contact permission is required separately',async()=>{const f=fixture();await settle();f.fields.contact_consent.checked=false;await f.submit();assert.equal(f.requests.length,0);});
test('draft, foreign endpoint and measurement-enabled context stay disabled',async()=>{for(const opts of [{mode:'draft'},{foreign:true},{measurement:true}]){const f=fixture(opts);await settle();await f.submit();assert.equal(f.requests.length,0);assert.equal(f.button.disabled,true);}});
