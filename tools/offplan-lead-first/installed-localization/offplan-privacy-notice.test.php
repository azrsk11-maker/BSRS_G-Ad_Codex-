<?php
namespace BSRE\Enquiries;

define('ABSPATH', __DIR__);
define('BSRE_OFFPLAN_LOCAL_PRIVACY_PAGE_IDS', [
    '/off-plan-dubai-de-de/' => 901, '/off-plan-dubai-fr-fr/' => 902, '/off-plan-dubai-zh-hant-tw/' => 903,
]);
$reuse_english_id = in_array('--reuse-english-id', $argv, true);
define('BSRE_PRIVACY_NOTICE_PAGE_ID', $reuse_english_id ? 901 : 900);

$site = 'https://blackswanrealestate.ae';
$posts = $permalinks = [];
function get_post(int $id) { return $GLOBALS['posts'][$id] ?? null; }
function get_page_template_slug(int $id): string { return get_post($id)->template; }
function get_page_uri(int $id): string { return get_post($id)->uri; }
function get_permalink(int $id): string { return $GLOBALS['permalinks'][$id]; }
function privacy_url(): string { return $GLOBALS['permalinks'][BSRE_PRIVACY_NOTICE_PAGE_ID]; }
function owned_parent_url(string $url, string $path = ''): string {
    return $path === '' || $url === $GLOBALS['site'] . $path ? $url : '';
}

function expect($actual, $expected, string $label): void {
    if ($actual !== $expected) throw new \RuntimeException($label);
}

require __DIR__ . '/offplan-privacy-notice.php';
$draft_dir = $argv[1] ?? '';
$permalinks[900] = $site . '/property-enquiry-privacy-notice/';
foreach (OFFPLAN_LOCAL_PRIVACY_NOTICES as $path => [$language, $slug, $digest]) {
    $id = BSRE_OFFPLAN_LOCAL_PRIVACY_PAGE_IDS[$path];
    $url = $site . '/' . $slug . '/';
    $body = file_get_contents($draft_dir . '/PROPERTY-ENQUIRY-NOTICE.' . $language . '.draft.html');
    expect(hash('sha256', $body), $digest, 'Exact reviewed article expected');
    $post = (object) ['post_type' => 'page', 'post_status' => 'publish', 'post_parent' => 0,
        'post_password' => '', 'post_name' => $slug, 'template' => '', 'uri' => $slug, 'post_content' => $body];
    $posts[$id] = $post;
    $permalinks[$id] = $url;
    if ($reuse_english_id && $language === 'de-DE') {
        expect(offplan_local_privacy_notice($path), [], 'Local notice cannot reuse the English page ID');
        expect(offplan_form_privacy_notice($path), ['url' => '', 'language' => 'en'], 'Reject a mislabeled English URL');
        echo "Held a reused English notice identity\n";
        exit;
    }
    $bound = ['url' => $url, 'language' => $language];
    expect(offplan_form_privacy_notice($path), $bound, 'Published notice should resolve');
    if ($language === 'de-DE') expect(offplan_country_ad_privacy_notice($path), $bound, 'Ads panel must share the form notice');

    foreach (['post_status' => 'draft', 'post_type' => 'post', 'post_parent' => 33, 'post_password' => 'locked',
        'post_name' => 'different-slug', 'template' => 'custom.php', 'uri' => 'parent/' . $slug,
        'post_content' => $body . "\n"] as $property => $invalid) {
        $original = $post->$property;
        $post->$property = $invalid;
        expect(offplan_local_privacy_notice($path), [], 'Changed native evidence must hold ' . $property);
        expect(offplan_form_privacy_notice($path), ['url' => privacy_url(), 'language' => 'en'], 'Form remains available');
        if ($language === 'de-DE') expect(offplan_country_ad_privacy_notice($path), [], 'Unverified disclosure must hold Ads');
        $post->$property = $original;
    }
    $permalinks[$id] = $url . '?unexpected=1';
    expect(offplan_local_privacy_notice($path), [], 'Wrong permalink must hold');
}
expect(offplan_form_privacy_notice('/enquire/off-plan/'), ['url' => privacy_url(), 'language' => 'en'], 'UAE notice unchanged');
expect(offplan_country_ad_privacy_notice('/off-plan-dubai-en-de/'), ['url' => privacy_url(), 'language' => 'en'], 'Regional English notice unchanged');
echo "Verified three localized notice bindings and fallback behavior\n";
