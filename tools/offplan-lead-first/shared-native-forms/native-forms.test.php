<?php
namespace {
define('ABSPATH', __DIR__); define('BSRE_NATIVE_FORMS_ENABLED', true);
define('BSRE_LEAD_HMAC_SECRET', str_repeat('synthetic-secret-', 4));
define('BSRE_LEAD_RECEIVER_URL', 'https://receiver.invalid/SYNTHETIC_ONLY');
class WP_REST_Response { public function __construct(public array $data, public int $status = 200, $headers = []) {} }
class Request {
    public array $headers;
    public function __construct(public string $raw, public string $route = '/bsre/v1/native-offplan/en/lead') {
        $this->headers = ['origin'=>'https://blackswanrealestate.ae', 'content-type'=>'application/json',
          'x-bsre-csrf'=>\BSRE\Enquiries\csrf_token(str_repeat('a',64),time()-3,\BSRE\NativeForms\salt('en')), 'x-bsre-consent-decision'=>'none'];
    }
    public function get_header($key) { return $this->headers[$key] ?? null; }
    public function get_body() { return $this->raw; }
    public function get_route() { return $this->route; }
}
class Store {
    public array $rows=[]; public bool $broken=false, $linkBroken=false;
    public function stage($row) {
        if ($this->broken) throw new \RuntimeException();
        $old=$this->rows[$row['request_id']]??null;
        if ($old && $old['fingerprint']!==$row['fingerprint']) throw new \DomainException();
        return $this->rows[$row['request_id']]=$old??$row;
    }
    public function link($id,$fingerprint,$lead,$event) { if($this->linkBroken) throw new \RuntimeException(); return $this->rows[$id]+['lead_id'=>$lead,'event_id'=>$event]; }
    public function uncertain($id,$fingerprint) { $this->rows[$id]['uncertain']=1; }
}
$capture=json_decode(file_get_contents(getenv('BSRE_NATIVE_CAPTURE')),true);
$posts=[];foreach($capture['pages'] as $p)$posts[$p['id']]=$p+['post_parent'=>0,'post_password'=>''];
$ready=true;$rate=false;$sends=[];$upstream='accepted';$store=new Store();$checks=0;
function check($value,$message) { global $checks; $checks++; if(!$value)throw new \RuntimeException($message); }
function add_action(...$args) {} function register_rest_route(...$args) {}
function get_post_type($id) { global $posts;return isset($posts[$id])?'page':''; }
function get_post_field($field,$id,$context='raw') { global $posts;$p=$posts[$id]??[];return match($field){'post_name'=>$p['slug']??'', 'post_content'=>$p['body']??'',default=>$p[$field]??''}; }
function get_page_uri($id) {global $posts;return $posts[$id]['slug']??'';}
function get_post_status($id) {global $posts;return $posts[$id]['status']??'';}
function get_permalink($id) {return home_url('/'.get_page_uri($id).'/');}
function home_url($path='/') {return 'https://blackswanrealestate.ae'.$path;}
function is_ssl(){return true;}function wp_salt($name){return str_repeat('synthetic-salt-',4);}
function wp_json_encode($v,$flags=0){return json_encode($v,$flags);}
function is_wp_error($v){return false;}
function wp_remote_retrieve_response_code($v){return $v['status'];}
function wp_remote_retrieve_body($v){return $v['body'];}
function is_page(){return true;}function get_queried_object_id(){return $GLOBALS['queried']??26943;}
function is_preview(){return $GLOBALS['preview']??false;}function current_user_can(...$args){return true;}
function nocache_headers(){}function status_header($v){$GLOBALS['http_status']=$v;}
function plugin_dir_url($file){return home_url('/wp-content/plugins/bsre-native-forms/');}
function rest_url($path){return home_url('/wp-json/'.$path);}
function esc_attr($v){return htmlspecialchars($v,ENT_QUOTES,'UTF-8');}function esc_html($v){return esc_attr($v);}function esc_url($v){return esc_attr($v);}
function get_the_title($id){global $posts;return $posts[$id]['title'];}
}
namespace BSRE\Enquiries {
const PLUGIN_VERSION='0.2.12';const CONSENT_NOTICE_VERSION='SYNTHETIC_NOTICE';
require getenv('BSRE_NATIVE_PROTOCOL');
function ready(){return $GLOBALS['ready'];}
function owned_parent_url($url,$path=''){return origin($url)===origin(home_url('/'))&&($path===''||parse_url($url,PHP_URL_PATH)===$path)?$url:'';}
function privacy_url(){return home_url('/property-enquiry-privacy-notice/');}
function same_origin_request($r){return $r->get_header('origin')==='https://blackswanrealestate.ae';}
function client_address(){return '192.0.2.10';}
function limited(...$args){return $GLOBALS['rate'];}
function response($status,$body){return new \WP_REST_Response($body,$status);}
function reply($status,$code,$retryable=false){return response($status,['accepted'=>false,'code'=>$code,'retryable'=>$retryable]);}
function consent_repository(){return $GLOBALS['store'];}
function consent_capture_clicks($p,$permitted,$now){return ['click_capture_state'=>'NOT_PERMITTED','gclid_first'=>'','gclid_last'=>'','gclid_first_captured_ms'=>0,'gclid_last_captured_ms'=>0];}
function consent_request_is_retry($r){return (string)$r->get_header('x-bsre-consent-retry')!=='';}
function consent_denied_snapshot(){return ['known'=>false,'measurement_eligible'=>false];}
function consent_mark_uncertain($h){if($h['recorded'])$h['repository']->uncertain($h['row']['request_id'],$h['row']['fingerprint']);}
function send_envelope($url,$raw){
    $e=json_decode($raw,true);\check(hash_equals($e['signature'],hash_hmac('sha256',"v1\n".$e['timestamp']."\n".$e['body'],BSRE_LEAD_HMAC_SECRET)),'signed wire');
    $GLOBALS['sends'][]=$e;
    return ['status'=>$GLOBALS['upstream']==='lost'?503:200,'body'=>json_encode($GLOBALS['upstream']==='missing'?['accepted'=>true]:['accepted'=>true,'lead_id'=>'BSRE-11111111-1111-4111-8111-111111111111','event_id'=>'evt_22222222-2222-4222-8222-222222222222'])];
}
}
namespace BSRE\NativeForms {
function header($value,$replace=true){$GLOBALS['response_headers'][]=$value;}
function headers_sent(){return false;}
}
namespace {
require getenv('BSRE_NATIVE_DIR').'/native-forms.php';
use BSRE\NativeForms as N;
$fields=['request_id'=>'33333333-3333-4333-8333-333333333333','role'=>'off_plan','name'=>'TEST SYNTHETIC ONLY','phone'=>'+971500000000','email'=>'','country'=>'Synthetic','area'=>'Synthetic','budget'=>'1000000','timeline'=>'In 1–3 months','funding'=>'','property_type'=>'Apartment','property_details'=>'','authority'=>'','contact_consent'=>true,'marketing_consent'=>false,'campaign'=>N\pages()['en']['campaign'],'landing_page'=>'https://blackswanrealestate.ae/enquire/off-plan/','attribution'=>['first'=>null,'last'=>null],'website'=>'','started_at'=>(int)(microtime(true)*1000)-5000];
$_COOKIE[N\cookie_name('en')]=str_repeat('a',64);
function request($change=[]){global $fields;return new Request(json_encode(array_replace($fields,$change),JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES));}
check(N\receive(request(),'en')->status===503,'draft rejected');check(count($sends)===0,'draft sends zero');
$posts[26943]['status']='publish';$posts[26945]['status']='publish';
check(N\live('en')&&N\live('de'),'both published candidates bind');
$posts[26943]['body'].='changed';check(!N\live('en'),'changed source held');$posts[26943]['body']=substr($posts[26943]['body'],0,-7);
$r=request();$r->headers['origin']='https://example.invalid';check(N\receive($r,'en')->status===403,'cross origin rejected');
$r=request();$r->headers['content-type']='text/plain';check(N\receive($r,'en')->status===415,'content type rejected');
$r=request();$r->headers['x-bsre-csrf']='invalid';check(N\receive($r,'en')->status===403,'invalid csrf');
$r=request();$r->headers['x-bsre-csrf']=\BSRE\Enquiries\csrf_token(str_repeat('a',64),time(),N\salt('en'));check(N\receive($r,'en')->status===403,'challenge too young');
check(N\receive(request(['contact_consent'=>false]),'en')->status===400,'contact required');
check(N\receive(request(['name'=>'']),'en')->status===400,'required name');
check(N\receive(request(['website'=>'bot']),'en')->status===400,'honeypot rejected');
check(N\receive(request(['campaign'=>'other']),'en')->status===400,'fixed campaign binding');
$r=request();$r->route='/bsre/v1/native-offplan/de/lead';check(N\receive($r,'de')->status===403,'cross-page token rejected');
check(N\receive(request(['attribution'=>['first'=>['landing_page'=>'https://example.invalid'],'last'=>null]]),'en')->status===400,'attribution held');
$r=request();$r->raw=str_repeat('x',18001);check(N\receive($r,'en')->status===413,'size limit');
$rate=true;check(N\receive(request(),'en')->status===429,'shared rate limit');$rate=false;
$ready=false;check(N\receive(request(),'en')->status===503,'upstream not configured');$ready=true;
$store->broken=true;check(N\receive(request(),'en')->status===503&&count($sends)===0,'storage failure sends nothing');$store->broken=false;
$upstream='lost';check(N\receive(request(),'en')->status===503,'lost ack remains uncertain');$first=$sends[0]['body'];
$upstream='accepted';$r=request();$r->headers['x-bsre-consent-retry']='1';$accepted=N\receive($r,'en');
check($accepted->status===200&&$accepted->data['accepted']===true,'durable receipt accepted');
check($first===$sends[1]['body'],'retry keeps exact body and UUID');
check($accepted->data['measurement_eligible']===false,'measurement denied');
check(N\receive(request(['name'=>'TEST changed']),'en')->status===409,'same UUID changed body held');
check($store->rows[$fields['request_id']]['known']===0&&$store->rows[$fields['request_id']]['subject_key']==='','no visitor tracking subject');
$de=$fields;$de['request_id']='44444444-4444-4444-8444-444444444444';$de['campaign']=N\pages()['de']['campaign'];
$_COOKIE[N\cookie_name('de')]=str_repeat('b',64);$r=new Request(json_encode($de),'/bsre/v1/native-offplan/de/lead');$r->headers['x-bsre-csrf']=\BSRE\Enquiries\csrf_token(str_repeat('b',64),time()-3,N\salt('de'));
check(N\receive($r,'de')->status===200,'German intake accepted');
$fields['request_id']='55555555-5555-4555-8555-555555555555';$upstream='missing';check(N\receive(request(),'en')->status===503,'incomplete receipt never success');
$_SERVER['REQUEST_METHOD']='GET';$response_headers=[];
ob_start();N\render('en');$html=ob_get_clean();
check(str_contains($html,'data-native-form')&&str_contains($html,'native-form.js'),'live document boots actual form client');
check(!str_contains($html,'<iframe')&&!str_contains($html,'googletagmanager'),'no injected tracking or iframe');
$csp=implode("\n",$response_headers);check(str_contains($csp,"form-action 'none'")&&str_contains($csp,"frame-src 'none'")&&str_contains($csp,"script-src-attr 'none'"),'response isolation');
preg_match("/script-src 'nonce-([a-f0-9]+)'/",$csp,$nonce);check(isset($nonce[1])&&str_contains($html,'nonce="'.$nonce[1].'"'),'nonce matches rendered scripts and style');
$preview=true;$posts[26943]['status']='draft';$response_headers=[];ob_start();N\render('en');$html=ob_get_clean();
check(!str_contains($html,'src="https://blackswanrealestate.ae/wp-content/plugins/bsre-native-forms/native-form.js"'),'draft omits submission client');
check(str_contains(implode("\n",$response_headers),"connect-src 'none'")&&str_contains($html,'Unpublished preview'),'draft cannot connect');
$queried=26945;$posts[26945]['status']='draft';$response_headers=[];ob_start();N\render('de');$html=ob_get_clean();
check(str_contains($html,'Unveröffentlichte Vorschau: Das Absenden ist deaktiviert.'),'German draft warning is localized');
check(str_contains($html,'lang="de"')&&str_contains($html,'Anfrage senden')&&!str_contains($html,'native-form.js"'),'German draft is translated and cannot submit');
$preview=false;$queried=0;ob_start();N\render('en');$html=ob_get_clean();check(!str_contains($html,'<form')&&$http_status===503,'wrong native query exposes no form');
echo json_encode(['schema'=>'bsre.native-forms.synthetic-php-test.v1','checks'=>$checks,'production_requests'=>0,'result'=>'PASS'])."\n";
}
