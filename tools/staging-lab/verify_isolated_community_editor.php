<?php
/** Store, render and undo exact buyer guide drafts inside a fresh SQLite WordPress fixture. */
if (!in_array($argc, [7, 9, 11], true) || PHP_SAPI !== 'cli') {
    throw new RuntimeException('Pass stock core, SQLite driver, private input root, empty scratch, manifest and its SHA-256. See audit handover for optional WXR arguments.');
}
[, $core, $sqlite, $input, $scratch, $manifestFile, $manifestPin] = $argv;
$mode = $argv[7] ?? 'editor';
$bundle = $argv[8] ?? '';
$started = microtime(true);

function verify(bool $condition, string $message): void {
    if (!$condition) {
        throw new RuntimeException($message);
    }
}

function exact(string $path, string $pin): string {
    $raw = file_get_contents($path);
    verify($raw !== false && hash('sha256', $raw) === $pin, 'Pinned input bytes changed.');
    return $raw;
}

function verifyDraftExchange(string $xml, array $guides, array $hierarchy): void {
    verify(!str_contains($xml, '<!DOCTYPE'), 'WXR document types are outside this exchange.');
    $parsed = simplexml_load_string($xml, SimpleXMLElement::class, LIBXML_NONET | LIBXML_NOERROR | LIBXML_NOWARNING);
    verify($parsed instanceof SimpleXMLElement && $parsed->getName() === 'rss' && count($parsed->channel) === 1 &&
        count($parsed->channel->item) === count($guides) + count($hierarchy),
        'WXR item count differs from the private manifest.');
    $author = $parsed->channel->children('wp', true)->author;
    verify(count($author) === 1 && (string) $author->author_login === 'isolated-reviews' &&
        (string) $author->author_email === 'reviewer@bsre-guide-review.invalid', 'Unexpected WXR author.');

    $hierarchyBySlug = [];
    foreach ($hierarchy as $path => $parentPath) {
        $hierarchyBySlug[basename($path)] = $path;
    }
    $drafts = $parents = $ids = [];
    foreach ($parsed->channel->item as $item) {
        $fields = $item->children('wp', true);
        $content = $item->children('content', true)->encoded;
        verify(count($fields->post_type) === 1 && count($fields->status) === 1 &&
            count($fields->post_id) === 1 && count($fields->post_name) === 1 &&
            count($fields->post_parent) === 1 && count($content) === 1 &&
            (string) $fields->post_type === 'page' && (string) $fields->status === 'draft' &&
            count($fields->comment) === 0 && count($item->category) === 0, 'WXR contains content other than review drafts.');
        $id = (string) $fields->post_id;
        $parentId = (string) $fields->post_parent;
        $slug = (string) $fields->post_name;
        verify((int) $id > 0 && (string) (int) $id === $id && (int) $parentId >= 0 &&
            (string) (int) $parentId === $parentId && !isset($ids[$id]), 'Invalid or repeated WXR draft ID.');
        $ids[$id] = true;
        if (count($fields->postmeta) === 0) {
            $path = $hierarchyBySlug[$slug] ?? null;
            verify($path !== null && (string) $content === '' && !isset($parents[$path]) &&
                (array_key_first($hierarchy) !== 'international' ||
                    (count($item->title) === 1 && (string) $item->title === $slug)),
                'Invalid or repeated WXR hierarchy draft.');
            $parents[$path] = ['id' => $id, 'parent_id' => $parentId];
            continue;
        }
        $brief = (string) $fields->postmeta->meta_value;
        verify(count($fields->postmeta) === 1 && count($fields->postmeta->meta_key) === 1 &&
            count($fields->postmeta->meta_value) === 1 && (string) $fields->postmeta->meta_key === 'bsre_brief_id' &&
            isset($guides[$brief]) && !isset($drafts[$brief]) &&
            $slug === basename($guides[$brief]['route']) && (string) $content === $guides[$brief]['body'] &&
            (!isset($guides[$brief]['exchange_title']) || (count($item->title) === 1 &&
                (string) $item->title === $guides[$brief]['exchange_title'])),
            'WXR draft metadata or bytes differ from the exact review input.');
        $drafts[$brief] = $parentId;
    }
    verify(count($parents) === count($hierarchy) && count($drafts) === count($guides), 'WXR is missing reviewed drafts.');
    foreach ($hierarchy as $path => $parentPath) {
        verify($parents[$path]['parent_id'] === ($parentPath === '' ? '0' : $parents[$parentPath]['id']),
            'WXR parent hierarchy differs from the reviewed routes.');
    }
    foreach ($drafts as $brief => $parentId) {
        verify($parentId === $parents[$guides[$brief]['parent_path']]['id'], 'WXR guide parent differs from the reviewed route.');
    }
}

function scopeBody(string $root, string $relative, string $pin, ?string $briefId): string {
    $directory = $briefId === null
        ? '(?!(?i:(?:PROJECT|OFF-PLAN|DEVELOPER|INTERNATIONAL|FINANCE|READY|COMMERCIAL|LUXURY|ROI|COMPARISON-EVENT)-[0-9]{3})/DRAFT\.)[a-zA-Z0-9-]+/(?:COMMUNITY-[0-9]{3}/)?'
        : '(?:[a-zA-Z0-9-]+/)?' . preg_quote($briefId, '~') . '/';
    verify((bool) preg_match('~^' . $directory . 'DRAFT\.private\.html$~D', $relative), 'Invalid guide body path.');
    $path = realpath($root . DIRECTORY_SEPARATOR . $relative);
    verify($path !== false && is_file($path) && str_starts_with($path, $root . DIRECTORY_SEPARATOR),
        'Guide body is outside the private input directory.');
    return exact($path, $pin);
}

function verifySingleEnquiryLink(string $body, string $expected, string $guideLabel, string $stage): void {
    $document = new DOMDocument();
    verify($document->loadHTML('<!doctype html><html><head><meta charset="UTF-8"></head><body>' .
        $body . '</body></html>', LIBXML_NONET | LIBXML_NOERROR | LIBXML_NOWARNING),
        'Invalid ' . strtolower($guideLabel) . ' guide markup.');
    $anchors = $document->getElementsByTagName('a');
    verify($anchors->length === 1 && $anchors->item(0)->getAttribute('href') === $expected,
        "$guideLabel body must contain the exact reviewed $stage enquiry anchor.");
}

$scratch = realpath($scratch);
$input = realpath($input);
$core = realpath($core);
$sqlite = realpath($sqlite);
$transports = [
    'curl_exec', 'curl_multi_exec', 'fsockopen', 'pfsockopen', 'stream_socket_client',
    'socket_create', 'socket_connect', 'ftp_connect', 'mail', 'exec', 'shell_exec', 'system',
    'passthru', 'proc_open', 'popen',
];
verify($scratch !== false && $input !== false && $core !== false && $sqlite !== false &&
    is_dir($scratch) && scandir($scratch) === ['.', '..'] &&
    !filter_var(ini_get('allow_url_fopen'), FILTER_VALIDATE_BOOLEAN) &&
    !filter_var(ini_get('allow_url_include'), FILTER_VALIDATE_BOOLEAN) &&
    PDO::getAvailableDrivers() === ['sqlite'] && !extension_loaded('mysqli') &&
    !extension_loaded('ffi') && array_filter($transports, 'function_exists') === [],
    'A fresh SQLite-only fixture with external transports and process execution disabled is required.');
exact("$core/wp-settings.php", '2e3185ee44bcdd9d9c4bef8ce4891827711dec2b5d5d4c08c951738ccef51f8d');
exact($sqlite, 'db5f5b9b4bcbcf38dfb8baeefa8155a1f1fb96b77c90083a619524fbae9f9d42');
verify($mode === ([7 => 'editor', 9 => 'wxr-export', 11 => 'wxr-import'][$argc]), 'Invalid isolated mode.');
if ($mode === 'wxr-export') {
    verify(!file_exists($bundle), 'Use a new WXR output file.');
} elseif ($mode === 'wxr-import') {
    $reviewExchange = exact($bundle, $argv[9]);
    exact($argv[10], 'd1b4d5c516351a5433fd98a58e1ff965c7822048d63de38840b6c7c506f422a6');
}
$manifest = json_decode(exact($manifestFile, $manifestPin), true, 20, JSON_THROW_ON_ERROR);
$guideScopes = [
    'bsre-isolated-guide-editor-v1' => ['communities', '/^COMMUNITY-[0-9]{3}$/D', 'Community'],
    'bsre-isolated-project-editor-v1' => ['projects', '/^PROJECT-(?!000)[0-9]{3}$/D', 'Project'],
    'bsre-isolated-off-plan-editor-v1' => ['investment', '/^OFF-PLAN-(?!000)[0-9]{3}$/D', 'Off-plan'],
    'bsre-isolated-developer-editor-v1' => ['developers', '/^DEVELOPER-(?!000)[0-9]{3}$/D', 'Developer'],
    'bsre-isolated-international-editor-v1' => ['international', '/^INTERNATIONAL-(?!000)[0-9]{3}$/D', 'International'],
    'bsre-isolated-finance-editor-v1' => ['investment', '/^FINANCE-[0-9]{3}$/D', 'Finance'],
    'bsre-isolated-ready-editor-v1' => ['property', '/^READY-[0-9]{3}$/D', 'Ready'],
    'bsre-isolated-commercial-editor-v1' => ['property', '/^COMMERCIAL-[0-9]{3}$/D', 'Commercial'],
    'bsre-isolated-luxury-editor-v1' => ['property', '/^LUXURY-(?:00[1-9]|01[0-9]|020)$/D', 'Luxury'],
    'bsre-isolated-roi-editor-v1' => ['investment', '/^ROI-(?:00[1-9]|01[0-9]|020)$/D', 'Rental economics'],
    'bsre-isolated-comparison-editor-v1' => ['compare', '/^COMPARISON-EVENT-(?:00[1-9]|01[0-2])$/D', 'Comparison'],
    'bsre-isolated-event-editor-v1' => ['events', '/^COMPARISON-EVENT-(?:01[3-9]|020)$/D', 'Event research'],
    'bsre-isolated-legacy-ready-editor-v1' => ['property', '/^READY-[0-9]{3}$/D', 'Legacy ready'],
    'bsre-isolated-ready-cta-correction-v1' => ['property', '/^READY-[0-9]{3}$/D', 'Ready CTA correction'],
];
verify(is_array($manifest) && count($manifest) === 2 &&
    is_string($manifest['schema'] ?? null) && isset($guideScopes[$manifest['schema']]) &&
    is_array($manifest['subjects'] ?? null) && count($manifest['subjects']) > 0 &&
    count($manifest['subjects']) <= 300, 'Invalid guide manifest.');

[$parentSlug, $briefPattern, $guideLabel] = $guideScopes[$manifest['schema']];
$isCommunity = $parentSlug === 'communities';
$isInternational = $parentSlug === 'international';
$resaleOnly = in_array($manifest['schema'], [
    'bsre-isolated-finance-editor-v1',
    'bsre-isolated-ready-editor-v1',
    'bsre-isolated-commercial-editor-v1',
    'bsre-isolated-luxury-editor-v1',
    'bsre-isolated-roi-editor-v1',
], true);
$isLegacyReady = $manifest['schema'] === 'bsre-isolated-legacy-ready-editor-v1';
$isReadyCtaCorrection = $manifest['schema'] === 'bsre-isolated-ready-cta-correction-v1';
$hasPinnedReadyBody = $isLegacyReady || $isReadyCtaCorrection;
// Exact first-30 body pins limit which drafts may retain historical link lists.
$legacyReadyBodies = [
    'READY-001' => ['/property/dubai-ready-property-purchase-guide/',
        '9d31f8c7653de524046c8e017752eb4118d61a2b4e07ef044a3aee2ea7f134b9'],
    'READY-002' => ['/property/dubai-marina-ready-apartment-research/',
        '9438c03d28acae086560ac2cf58ec61f2ac223b9231eaa567e07d668fc0eef40'],
    'READY-003' => ['/property/downtown-dubai-ready-home-research/',
        '805f0710f3e9cbbe4a31a5628f9bd32ac215378ab77fd2f9a9800dfeff67862d'],
    'READY-005' => ['/property/business-bay-resale-apartment-research/',
        'ebdc6b3327240ad7095f8ac53fc83fc666fd8cacf55b1cb820743fdb9034868a'],
    'READY-006' => ['/property/jumeirah-village-circle-resale-research/',
        '616ec78bacc7d48568ad42213bb46c4114349c06333d097cf0df2c0803b8780b'],
];
$readyCtaCorrectionPins = [
    'READY-002' => '78ce808fe8fb7dff8488463789b5eda0e799637e169d8d99b5fd98ad3eca0fd3',
    'READY-003' => '936e118d215e7102f667711513d45f9a3b361adcce5d11086e08d26886772522',
    'READY-005' => 'd5e740f474f3f30f1222912515c92afb8f271d82d84d4186e79cf5e7ff0b68db',
    'READY-006' => '137cd551665aa66e1900c906bada0aaff67397a5e19e1a345f313bed39c8cf08',
];
$registeredResaleRoutes = [
    'FINANCE-001' => '/investment/dubai-resident-mortgage-eligibility-questions/',
    'FINANCE-002' => '/investment/dubai-nonresident-mortgage-requirements/',
    'FINANCE-003' => '/investment/dubai-mortgage-affordability-methodology/',
    'FINANCE-004' => '/investment/dubai-mortgage-rate-and-fee-comparison/',
    'FINANCE-005' => '/investment/dubai-mortgage-preapproval-preparation/',
    'FINANCE-006' => '/investment/dubai-cash-versus-mortgage-purchase-costs/',
    'FINANCE-007' => '/investment/dubai-dld-and-total-buying-cost-guide/',
    'FINANCE-008' => '/investment/dubai-off-plan-registration-cost-questions/',
    'FINANCE-009' => '/investment/dubai-resale-transfer-procedure/',
    'FINANCE-010' => '/investment/dubai-noc-and-title-deed-verification-questions/',
    'FINANCE-011' => '/investment/dubai-project-escrow-checking-workflow/',
    'FINANCE-012' => '/investment/dubai-spa-and-reservation-document-checklist/',
    'FINANCE-013' => '/investment/dubai-annual-service-charge-guide/',
    'FINANCE-014' => '/investment/dubai-golden-visa-property-eligibility-questions/',
    'FINANCE-015' => '/investment/dubai-mortgaged-property-golden-visa-questions/',
    'FINANCE-016' => '/investment/dubai-foreign-property-ownership-guide/',
    'FINANCE-017' => '/investment/dubai-nonresident-property-document-checklist/',
    'FINANCE-018' => '/investment/dubai-property-investment-consultation/',
    'FINANCE-019' => '/investment/dubai-property-viewing-and-appointment-guide/',
    'FINANCE-020' => '/investment/dubai-property-inheritance-and-ownership-questions/',
    'READY-007' => '/property/jumeirah-lakes-towers-ready-home-research/',
    'READY-008' => '/property/al-furjan-ready-property-research/',
    'READY-009' => '/property/dubai-hills-estate-ready-property-research/',
    'READY-010' => '/property/town-square-dubai-resale-research/',
    'READY-011' => '/property/mudon-resale-home-research/',
    'READY-012' => '/property/villanova-resale-home-research/',
    'READY-013' => '/property/arabian-ranches-resale-villa-research/',
    'READY-014' => '/property/city-walk-resale-apartment-research/',
    'READY-015' => '/property/palm-jumeirah-resale-property-research/',
    'READY-016' => '/property/dubai-vacant-versus-tenanted-purchase/',
    'READY-017' => '/property/dubai-tenanted-property-buyer-checklist/',
    'READY-018' => '/property/dubai-resale-viewing-checklist/',
    'READY-019' => '/property/dubai-resale-transfer-and-cost-checklist/',
    'READY-020' => '/property/dubai-ready-property-availability-checks/',
    'COMMERCIAL-001' => '/property/business-bay-office-purchase-research/',
    'COMMERCIAL-002' => '/property/difc-office-ownership-research/',
    'COMMERCIAL-003' => '/property/jumeirah-lakes-towers-office-research/',
    'COMMERCIAL-004' => '/property/business-bay-retail-unit-research/',
    'COMMERCIAL-005' => '/property/dubai-south-warehouse-research/',
    'COMMERCIAL-006' => '/property/al-quoz-industrial-property-research/',
    'COMMERCIAL-007' => '/property/dubai-showroom-property-research/',
    'COMMERCIAL-008' => '/property/dubai-whole-floor-office-purchase-research/',
    'COMMERCIAL-009' => '/property/dubai-small-office-ownership-guide/',
    'COMMERCIAL-010' => '/property/dubai-fitted-versus-shell-and-core-offices/',
    'COMMERCIAL-011' => '/property/dubai-commercial-property-service-charges/',
    'COMMERCIAL-012' => '/property/dubai-commercial-net-income-methodology/',
    'COMMERCIAL-013' => '/property/dubai-vacant-versus-leased-commercial-assets/',
    'COMMERCIAL-014' => '/property/dubai-leased-commercial-asset-due-diligence/',
    'COMMERCIAL-015' => '/property/dubai-commercial-free-zone-versus-mainland-questions/',
    'COMMERCIAL-016' => '/property/dubai-commercial-property-financing-questions/',
    'COMMERCIAL-017' => '/property/dubai-retail-property-investor-checklist/',
    'COMMERCIAL-018' => '/property/dubai-commercial-purchase-cost-guide/',
    'COMMERCIAL-019' => '/property/dubai-commercial-viewing-checklist/',
    'COMMERCIAL-020' => '/property/dubai-commercial-resale-and-exit-research/',
    'LUXURY-001' => '/property/dubai-luxury-property-due-diligence/',
    'LUXURY-002' => '/property/dubai-branded-residence-buying-guide/',
    'LUXURY-003' => '/property/dubai-branded-versus-unbranded-ownership-costs/',
    'LUXURY-004' => '/property/dubai-penthouse-layout-and-ownership-questions/',
    'LUXURY-005' => '/property/dubai-waterfront-apartment-considerations/',
    'LUXURY-006' => '/property/dubai-beachfront-villa-considerations/',
    'LUXURY-007' => '/property/dubai-golf-community-villa-considerations/',
    'LUXURY-008' => '/property/dubai-private-pool-property-checks/',
    'LUXURY-009' => '/property/dubai-large-apartment-layout-comparisons/',
    'LUXURY-010' => '/property/dubai-premium-property-service-charge-review/',
    'LUXURY-011' => '/property/palm-jumeirah-villa-research/',
    'LUXURY-012' => '/property/palm-jebel-ali-villa-research/',
    'LUXURY-013' => '/property/dubai-hills-estate-villa-research/',
    'LUXURY-014' => '/property/jumeirah-golf-estates-villa-research/',
    'LUXURY-015' => '/property/dubai-harbour-premium-residence-research/',
    'LUXURY-016' => '/property/downtown-dubai-premium-apartment-research/',
    'LUXURY-017' => '/property/orla-ownership-cost-questions/',
    'LUXURY-018' => '/property/the-lana-residences-service-and-ownership-questions/',
    'LUXURY-019' => '/property/w-residences-dubai-harbour-brand-and-ownership-questions/',
    'LUXURY-020' => '/property/dubai-villa-versus-townhouse-lifestyle-costs/',
    'ROI-001' => '/investment/dubai-gross-versus-net-rental-yield/',
    'ROI-002' => '/investment/dubai-rental-yield-research-methodology/',
    'ROI-003' => '/investment/dubai-service-charge-impact-on-returns/',
    'ROI-004' => '/investment/dubai-property-vacancy-stress-test/',
    'ROI-005' => '/investment/dubai-mortgage-financed-property-cash-flow/',
    'ROI-006' => '/investment/dubai-purchase-cost-break-even-research/',
    'ROI-007' => '/investment/dubai-foreign-currency-return-scenarios/',
    'ROI-008' => '/investment/dubai-capital-appreciation-evidence-and-risks/',
    'ROI-009' => '/investment/dubai-hills-estate-rental-economics-research/',
    'ROI-010' => '/investment/jumeirah-village-circle-rental-economics-research/',
    'ROI-011' => '/investment/dubai-marina-rental-economics-research/',
    'ROI-012' => '/investment/business-bay-rental-economics-research/',
    'ROI-016' => '/investment/dubai-ready-versus-off-plan-investment-scenarios/',
    'ROI-017' => '/investment/dubai-villa-versus-apartment-net-return-research/',
    'ROI-018' => '/investment/dubai-long-term-versus-short-stay-assumptions/',
    'ROI-019' => '/investment/dubai-property-exit-cost-and-liquidity-research/',
    'ROI-020' => '/investment/dubai-property-portfolio-consultation-framework/',
];
$enquiryStage = $resaleOnly ? 'resale' : 'off-plan';
$slugPattern = '[a-z0-9]+(?:-[a-z0-9]+)*';
$routePattern = $isInternational ? "~^/international/($slugPattern)/($slugPattern)/$~D"
    : '~^/' . $parentSlug . '/[a-z0-9-]+/$~D';
$stageCtas = ['/enquire/resale/', '/enquire/off-plan/'];
$allowedPublishers = ['nshama.ae', 'nshamacommunity.ae', 'rta.ae'];
$guides = $routes = [];
$hierarchy = [$parentSlug => ''];
foreach ($manifest['subjects'] as $id => $row) {
    verify((bool) preg_match($briefPattern, $id) && is_array($row) && count($row) === 4 &&
        is_string($row['route'] ?? null) && preg_match($routePattern, $row['route'], $segments) &&
        is_string($row['body_path'] ?? null) && is_string($row['body_sha256'] ?? null) &&
        is_array($row['links'] ?? null) && array_is_list($row['links']) && $row['links'] !== [],
        'Invalid guide subject or route.');
    verify(!$resaleOnly || ($registeredResaleRoutes[$id] ?? null) === $row['route'],
        "$guideLabel subject does not match its registered route.");
    if ($isLegacyReady) {
        verify(($legacyReadyBodies[$id] ?? null) === [$row['route'], $row['body_sha256']],
            'Legacy ready subject does not match its registered route and contact body.');
    } elseif ($isReadyCtaCorrection) {
        verify(($legacyReadyBodies[$id][0] ?? null) === $row['route'] &&
            ($readyCtaCorrectionPins[$id] ?? null) === $row['body_sha256'],
            'Ready CTA correction subject does not match its registered route and corrected body.');
    }
    if ($hasPinnedReadyBody) {
        verify($row['body_path'] === "$id/DRAFT.private.html", 'Invalid ' . strtolower($guideLabel) . ' body path.');
    }
    verify($isCommunity || $hasPinnedReadyBody || $row['links'] === ["https://blackswanrealestate.ae/enquire/$enquiryStage/"],
        "$guideLabel drafts must have the exact reviewed $enquiryStage enquiry link.");
    verify(!isset($routes[$row['route']]), 'Guide routes must be unique.');
    $routes[$row['route']] = true;
    $ctas = [];
    foreach ($row['links'] as $link) {
        verify(is_string($link), 'Guide links must be strings.');
        $relative = str_starts_with($link, 'https://blackswanrealestate.ae/')
            ? substr($link, strlen('https://blackswanrealestate.ae')) : $link;
        if (in_array($relative, $stageCtas, true)) {
            $ctas[] = $relative;
            continue;
        }
        verify($hasPinnedReadyBody || ($id === 'COMMUNITY-009' && str_starts_with($link, 'https://') &&
            in_array(parse_url($link, PHP_URL_HOST), $allowedPublishers, true) &&
            parse_url($link, PHP_URL_USER) === null), 'Unexpected guide link.');
    }
    if ($isReadyCtaCorrection) {
        verify($ctas === ['/enquire/resale/'] &&
            in_array('https://blackswanrealestate.ae/enquire/resale/', $row['links'], true),
            'Ready CTA correction must have exactly one literal registered resale enquiry link.');
    }
    verify(($hasPinnedReadyBody || $ctas !== []) && count($ctas) === count(array_unique($ctas)),
        'Unexpected stage enquiry links.');
    $body = scopeBody($input, $row['body_path'], $row['body_sha256'], $isCommunity ? null : $id);
    verify(!preg_match('/<\s*(script|iframe|form|img|style|input|button)\b|\bon\w+=/i', $body),
        'Unexpected active or non-editorial markup.');
    $parentPath = $parentSlug;
    if ($isInternational) {
        [, $country, $slug] = $segments;
        verify(count(array_unique([$parentSlug, $country, $slug])) === 3, 'International guide route repeats a hierarchy segment.');
        $parentPath .= '/' . $country;
        $hierarchy[$parentPath] = $parentSlug;
        // WordPress Importer deduplicates equal titles and dates across parents.
        $row['exchange_title'] = trim($row['route'], '/');
    }
    if ($isInternational || $resaleOnly || in_array($parentSlug, ['compare', 'events'], true)) {
        verifySingleEnquiryLink($body, $row['links'][0], $guideLabel, $enquiryStage);
    }
    $guides[$id] = $row + ['body' => $body, 'stage_ctas' => count($ctas), 'parent_path' => $parentPath];
}
verify(!$isLegacyReady || count($guides) === count($legacyReadyBodies), 'Incomplete legacy ready review scope.');
verify(!$isReadyCtaCorrection || count($guides) === count($readyCtaCorrectionPins),
    'Incomplete ready CTA correction review scope.');
if ($mode === 'wxr-import') {
    verifyDraftExchange($reviewExchange, $guides, $hierarchy);
}

define('ABSPATH', rtrim($core, '/\\') . '/');
define('WP_CONTENT_DIR', "$scratch/wp-content");
define('WP_CONTENT_URL', 'http://bsre-guide-review.invalid/wp-content');
define('WP_HOME', 'http://bsre-guide-review.invalid');
define('WP_SITEURL', WP_HOME);
define('DB_NAME', 'synthetic_guide_review');
define('DB_USER', 'synthetic_sqlite');
define('DB_PASSWORD', '');
define('DB_HOST', 'NO_NETWORK_SQLITE');
define('DB_CHARSET', 'utf8mb4');
define('DB_COLLATE', '');
define('DB_PATH', "$scratch/editor.synthetic.sqlite");
define('DB_ENGINE', 'sqlite');
define('WP_HTTP_BLOCK_EXTERNAL', true);
define('DISABLE_WP_CRON', true);
define('WP_AUTO_UPDATE_CORE', false);
define('AUTOMATIC_UPDATER_DISABLED', true);
define('DISALLOW_FILE_MODS', true);
define('WP_INSTALLING', true);
$table_prefix = 'draft_guide_';
$GLOBALS['bsre_transport_attempts'] = 0;
foreach (['pre_http_request', 'pre_wp_mail'] as $hook) {
    $GLOBALS['wp_filter'][$hook][PHP_INT_MIN][] = [
        'function' => static function () use ($hook) {
            ++$GLOBALS['bsre_transport_attempts'];
            return $hook === 'pre_wp_mail' ? false : new WP_Error('isolated_fixture', 'External transport disabled.');
        },
        'accepted_args' => 0,
    ];
}
$_SERVER['HTTP_HOST'] = 'bsre-guide-review.invalid';
$_SERVER['SERVER_NAME'] = $_SERVER['HTTP_HOST'];
$_SERVER['REQUEST_URI'] = '/';
$_SERVER['REQUEST_METHOD'] = 'GET';
verify(mkdir(WP_CONTENT_DIR) && file_put_contents(WP_CONTENT_DIR . '/db.php',
    '<?php require ' . var_export($sqlite, true) . ';') !== false, 'Cannot prepare isolated content root.');

require ABSPATH . 'wp-settings.php';
require_once ABSPATH . 'wp-admin/includes/upgrade.php';
make_db_current_silent();
populate_options();
wp_installing(false);
verify($wp_version === '7.1.5' && file_exists(DB_PATH) && !is_multisite() && !is_user_logged_in(),
    'Unexpected local WordPress fixture.');
update_option('blogname', 'Isolated buyer guide review');
update_option('blog_public', '0');

function insertDraft(string $slug, int $parent, string $body, int $author = 0, ?string $title = null): WP_Post {
    $id = wp_insert_post(wp_slash([
        'post_title' => $title ?? $slug, 'post_name' => $slug, 'post_type' => 'page',
        'post_status' => 'draft', 'post_parent' => $parent, 'post_content' => $body, 'post_author' => $author,
    ]), true);
    verify(is_int($id) && $id > 0, 'Draft storage failed in the isolated fixture.');
    $stored = get_post($id);
    verify($stored instanceof WP_Post && $stored->post_content === $body && $stored->post_status === 'draft' &&
        $stored->post_parent === $parent && $stored->post_name === $slug, 'Stored draft bytes or identity changed.');
    return $stored;
}

$reviewer = 0;
$archiveHash = null;
if ($mode !== 'editor') {
    $reviewer = wp_insert_user(['user_login' => 'isolated-reviews', 'user_pass' => wp_generate_password(),
        'user_email' => 'reviewer@bsre-guide-review.invalid', 'role' => 'administrator']);
    verify(is_int($reviewer) && $reviewer > 0, 'Unable to create fictional author for draft exchange.');
}

function fixtureHierarchy(array $hierarchy, int $reviewer, bool $imported): array {
    $parents = [];
    foreach ($hierarchy as $path => $parentPath) {
        $parentId = $parentPath === '' ? 0 : $parents[$parentPath]->ID;
        $post = $imported ? get_page_by_path($path) : insertDraft(basename($path), $parentId, '', $reviewer);
        verify($post instanceof WP_Post && $post->post_status === 'draft' && $post->post_parent === $parentId &&
            (int) $post->post_author === $reviewer && $post->post_content === '' && get_page_uri($post->ID) === $path &&
            (!$imported || $parentPath !== '' || $post->ID !== 1), 'Draft hierarchy does not match the reviewed scope.');
        $anonymous = new WP_Query(['pagename' => $path]);
        verify(!$anonymous->have_posts() && !is_user_logged_in(), 'Anonymous query exposed a hierarchy draft.');
        $parents[$path] = $post;
    }
    return $parents;
}

// The target control occupies the source root ID to exercise native parent remapping.
$parents = $mode === 'wxr-import' ? [] : fixtureHierarchy($hierarchy, $reviewer, false);
$control = insertDraft('unrelated-fixture-control', 0, '<p>Unrelated fixture draft.</p>');
$controlBytes = $control->post_content;
if ($mode === 'wxr-import') {
    verify($control->ID === 1 && get_page_by_path($parentSlug) === null, 'Import target is not the expected empty hierarchy.');
    $unpack = "$scratch/importer";
    (new PharData($argv[10]))->extractTo($unpack);
    define('WP_LOAD_IMPORTERS', true);
    require "$unpack/wordpress-importer/wordpress-importer.php";
    add_filter('import_allow_create_users', '__return_false');
    add_filter('import_allow_fetch_attachments', '__return_false');
    $_POST['imported_authors'] = ['isolated-reviews'];
    $_POST['user_map'] = [$reviewer];
    wp_set_current_user($reviewer);
    $importer = new WP_Import();
    $importer->fetch_attachments = false;
    ob_start();
    $importer->import($bundle, ['rewrite_urls' => false]);
    ob_end_clean();
    wp_set_current_user(0);
    $parents = fixtureHierarchy($hierarchy, $reviewer, true);
    verify(count(get_users()) === 1 && get_posts(['post_type' => 'attachment', 'post_status' => 'any']) === [],
        'Import created other authors or attachments.');
    $archiveHash = $argv[9];
}
$subjects = $owned = [];
foreach ($guides as $guideId => $row) {
    $slug = basename($row['route']);
    $parent = $parents[$row['parent_path']];
    $existing = get_page_by_path(trim($row['route'], '/'));
    if ($mode === 'wxr-import') {
        verify($existing instanceof WP_Post && $existing->post_status === 'draft' &&
            $existing->post_content === $row['body'] && (int) $existing->post_author === $reviewer &&
            $existing->post_parent === $parent->ID && get_post_meta($existing->ID, 'bsre_brief_id', true) === $guideId &&
            (!isset($row['exchange_title']) || $existing->post_title === $row['exchange_title']),
            'Imported post bytes, status, parent, author or brief ID changed.');
        $post = $existing;
    } else {
        verify($existing === null, 'Local guide route is already occupied.');
        $post = insertDraft($slug, $parent->ID, $row['body'], $reviewer, $row['exchange_title'] ?? null);
        if ($mode === 'wxr-export') {
            verify((bool) add_post_meta($post->ID, 'bsre_brief_id', $guideId, true), 'Could not bind export brief ID.');
        }
    }
    verify('/' . get_page_uri($post->ID) . '/' === $row['route'], 'Native parent and slug changed.');
    setup_postdata($post);
    $markup = apply_filters('the_content', $post->post_content);
    verify(trim($markup) !== '', 'Stored guide rendered empty.');
    $html = new WP_HTML_Tag_Processor($markup);
    $links = [];
    while ($html->next_tag('A')) {
        $links[] = $html->get_attribute('href');
    }
    verify($links === $row['links'], 'Rendered guide links differ from exact reviewed hrefs.');
    $anonymous = new WP_Query(['pagename' => trim($row['route'], '/')]);
    verify(!$anonymous->have_posts() && !is_user_logged_in(), 'Anonymous query exposed a local draft.');
    $owned[$post->ID] = ['route' => $row['route'], 'parent_id' => $parent->ID];
    $subjects[$guideId] = ['route' => $row['route'], 'body_sha256' => $row['body_sha256'],
        'rendered_links' => count($links), 'rendered_stage_ctas' => $row['stage_ctas']];
}
wp_reset_postdata();
$visible = get_posts(['post_type' => 'page', 'post_status' => 'publish', 'numberposts' => -1]);
verify($visible === [], 'Unexpected published fixture page.');

if ($mode === 'wxr-export') {
    require ABSPATH . 'wp-admin/includes/export.php';
    ob_start();
    export_wp(['content' => 'page', 'status' => 'draft', 'author' => $reviewer]);
    $xml = ob_get_clean();
    if ($hasPinnedReadyBody) {
        // XML parsers normalize literal carriage returns, including inside CDATA.
        $xml = preg_replace_callback(
            '~(<content:encoded><!\[CDATA\[)(.*?)(\]\]></content:encoded>)~s',
            static fn (array $parts): string => $parts[1] . str_replace("\r", ']]>&#13;<![CDATA[', $parts[2]) . $parts[3],
            $xml
        );
        verify(is_string($xml), 'Could not preserve the legacy WXR content line endings.');
    }
    verifyDraftExchange($xml, $guides, $hierarchy);
    $output = fopen($bundle, 'xb');
    verify($output !== false && fwrite($output, $xml) === strlen($xml) && fclose($output), 'WXR write failed.');
    $archiveHash = hash('sha256', $xml);
}

foreach ($owned as $draftId => $draftScope) {
    $route = $draftScope['route'];
    $draft = get_post($draftId);
    verify($draft instanceof WP_Post && $draft->post_status === 'draft' && $draft->post_parent === $draftScope['parent_id'] &&
        '/' . get_page_uri($draftId) . '/' === $route, 'Rollback scope changed before deleting draft.');
    verify(wp_delete_post($draftId, true) instanceof WP_Post && get_post($draftId) === null &&
        get_page_by_path(trim($route, '/')) === null, 'Isolated draft rollback failed.');
}
$retained = get_posts(['post_type' => 'page', 'post_status' => 'any', 'numberposts' => -1, 'fields' => 'ids']);
sort($retained);
$expectedRetained = [...array_column($parents, 'ID'), $control->ID];
sort($expectedRetained);
verify($retained === $expectedRetained && get_post($control->ID)->post_content === $controlBytes &&
    get_post_status($control->ID) === 'draft' &&
    $GLOBALS['bsre_transport_attempts'] === 0, 'Rollback affected fixture controls or tried a transport.');
foreach ($parents as $path => $post) {
    $retainedParent = get_post($post->ID);
    verify($retainedParent instanceof WP_Post && $retainedParent->post_status === 'draft' && $retainedParent->post_content === '' &&
        $retainedParent->post_parent === $post->post_parent && get_page_uri($post->ID) === $path,
        'Rollback affected a hierarchy control.');
}

echo json_encode([
    'status' => 'MATCHED_ISOLATED_GUIDE_DRAFTS_AND_ROLLBACK', 'mode' => $mode, 'wxr_sha256' => $archiveHash,
    'manifest_sha256' => $manifestPin, 'wordpress' => $wp_version, 'php' => PHP_VERSION,
    'stored_drafts' => count($subjects), 'anonymous_query_exclusions' => count($subjects),
    'published_fixture_pages' => count($visible), 'restored_empty_guide_routes' => count($owned),
    'retained_fixture_controls' => count($retained),
    'rendered_links' => array_sum(array_column($subjects, 'rendered_links')),
    'rendered_stage_ctas' => array_sum(array_column($subjects, 'rendered_stage_ctas')),
    'external_transport_attempts' => $GLOBALS['bsre_transport_attempts'],
    'subjects' => $subjects, 'elapsed_seconds' => round(microtime(true) - $started, 3),
], JSON_PRETTY_PRINT | JSON_THROW_ON_ERROR), PHP_EOL;
