<?php
/** Parse exact private guides with the stock WordPress block parser. */
if ($argc !== 3) {
    throw new RuntimeException('Pass the isolated WordPress wp-includes directory and the private scope JSON.');
}
$includes = $argv[1];
require $includes . '/version.php';
foreach (['block', 'frame'] as $component) {
    require $includes . "/class-wp-block-parser-$component.php";
}
require $includes . '/class-wp-block-parser.php';

$scopePath = realpath($argv[2]);
if ($scopePath === false || !is_file($scopePath)) {
    throw new RuntimeException('The private scope file is required.');
}
$scopeRaw = file_get_contents($scopePath);
$scope = json_decode($scopeRaw, true, 20, JSON_THROW_ON_ERROR);
if (!is_array($scope) || array_is_list($scope) || !$scope) {
    throw new RuntimeException('Expected at least one explicitly selected guide.');
}
$offPlan = 'https://blackswanrealestate.ae/enquire/off-plan/';
$resale = 'https://blackswanrealestate.ae/enquire/resale/';
$allowedEnquiryLinks = [$resale, $offPlan];
$publishers = [
    'dp.ae', 'www.dp.ae', 'dubaiholding.com', 'www.dubaiholding.com',
    'dubaiholdingrealestate.com', 'www.dubaiholdingrealestate.com', 'dubaiholdingcommunities.ae',
    'www.dubaiholdingcommunities.ae', 'emaar.com', 'www.emaar.com', 'properties.emaar.com',
    'ecm.ae', 'www.ecm.ae', 'communities.emaar.com', 'uae.emaar.com',
    'nakheel.com', 'www.nakheel.com', 'dubaisouth.ae', 'www.dubaisouth.ae',
    'imtiaz.ae', 'sobharealty.com', 'meraas.com', 'www.arada.com',
    'jlt.ae', 'dmcc.ae', 'rta.ae', 'www.rta.ae', 'dubailand.gov.ae',
    'www.dubaiharbour.com', 'english.cscec.com',
];
$result = [];
foreach ($scope as $id => $guide) {
    $existingEnquiryLinks = $guide['enquiry_links'] ?? null;
    if (!preg_match('/^(COMMUNITY|PROJECT|OFF-PLAN|DEVELOPER|INTERNATIONAL|FINANCE|READY|COMMERCIAL|LUXURY|ROI|COMPARISON-EVENT)-([0-9]{3})$/D', $id, $identity)) {
        throw new RuntimeException('Unexpected private guide identity, route or CTA scope.');
    }
    $parentPattern = match ($identity[1]) {
        'COMMUNITY' => 'communities',
        'PROJECT' => 'projects',
        'OFF-PLAN', 'FINANCE', 'ROI' => 'investment',
        'DEVELOPER' => 'developers',
        'INTERNATIONAL' => 'international/[a-z0-9-]+',
        'READY', 'COMMERCIAL', 'LUXURY' => 'property',
        'COMPARISON-EVENT' => (int) $identity[2] >= 13 ? 'events' : 'compare',
    };
    $exactEnquiry = match ($identity[1]) {
        'COMMUNITY' => null,
        'FINANCE', 'READY', 'COMMERCIAL', 'LUXURY', 'ROI' => $resale,
        default => $offPlan,
    };
    if (!is_string($guide['route'] ?? null) || !preg_match("~^/$parentPattern/[a-z0-9-]+/$~D", $guide['route'])
        || !$existingEnquiryLinks || !is_array($existingEnquiryLinks) || !array_is_list($existingEnquiryLinks)
        || array_filter($existingEnquiryLinks, static fn ($url) => !in_array($url, $allowedEnquiryLinks, true))
        || count($existingEnquiryLinks) !== count(array_unique($existingEnquiryLinks))
        || ($exactEnquiry !== null && $existingEnquiryLinks !== [$exactEnquiry])) {
        throw new RuntimeException('Unexpected private guide identity, route or CTA scope.');
    }
    $route = $guide['route'];
    $path = dirname($scopePath) . '/' . $id;
    $draft = file_get_contents($path . '/DRAFT.private.html');
    $sources = file_get_contents($path . '/SOURCES.md');
    if ($draft === false || !$sources || !str_contains($sources, $id) || !str_contains($sources, $route)) {
        throw new RuntimeException("Missing source record for $id");
    }
    if (preg_match('/<\s*(script|iframe|form|style|img|h1|input|button)\b|\bon\w+=/i', $draft)) {
        throw new RuntimeException("Unexpected active or non-editorial markup for $id");
    }
    $blocks = 0;
    $headings = [];
    foreach ((new WP_Block_Parser())->parse($draft) as $block) {
        if ($block['blockName'] === null && trim($block['innerHTML']) === '') {
            continue;
        }
        if ($block['innerBlocks'] !== [] || !in_array($block['blockName'], ['core/paragraph', 'core/heading'], true)) {
            throw new RuntimeException("Unexpected or unparsed block for $id");
        }
        if ($block['blockName'] === 'core/heading') {
            $level = $block['attrs']['level'] ?? 2;
            if (!in_array($level, [2, 3], true) || !preg_match('/^\s*<h' . $level . '\b/i', $block['innerHTML'])) {
                throw new RuntimeException("Native heading differs from its markup for $id");
            }
            $headings[] = $level;
        }
        $blocks++;
    }
    preg_match_all('/href="([^"]+)"/', $draft, $matches);
    if ($exactEnquiry !== null && ($matches[1] !== [$exactEnquiry] || preg_match_all('/<a\b/i', $draft) !== 1)) {
        throw new RuntimeException("Expected one exact registered enquiry link for $id");
    }
    $links = array_unique(array_map(static function ($url) {
        $url = html_entity_decode($url, ENT_QUOTES | ENT_HTML5);
        return str_starts_with($url, '/enquire/') ? 'https://blackswanrealestate.ae' . $url : $url;
    }, $matches[1]));
    $external = [];
    foreach (array_diff($links, $existingEnquiryLinks) as $link) {
        $host = parse_url($link, PHP_URL_HOST);
        if (!str_starts_with($link, 'https://') || !in_array($host, $publishers, true)
            || parse_url($link, PHP_URL_USER) !== null || !str_contains($sources, $link)) {
            throw new RuntimeException("Link outside the exact publisher source record for $id");
        }
        $external[] = $host;
    }
    preg_match_all('~https://[^\s)<>]+~', $sources, $referenceMatches);
    $referencePublishers = match ($id) {
        'COMMUNITY-023', 'COMMUNITY-024' => [...$publishers, 'www.damacgroup.com', 'www.damacproperties.com',
            'preprod.damacproperties.com', 'dubailand.gov.ae'],
        'COMMUNITY-025', 'COMMUNITY-026' => [...$publishers, 'www.wasl.ae', 'www.dm.gov.ae', 'dubailand.gov.ae'],
        'COMMUNITY-027' => [...$publishers, 'www.arada.com', 'www.wasl.ae', 'www.dubaigolf.com', 'dubailand.gov.ae'],
        'COMMUNITY-028' => [...$publishers, 'dubaimaritimecity.com', 'www.dpworld.com', 'www.deyaar.ae', 'dubailand.gov.ae'],
        'COMMUNITY-029' => [...$publishers, 'mag.global', 'gis.dda.gov.ae', 'www.imgworlds.com', 'dubailand.gov.ae'],
        'COMMUNITY-030' => [...$publishers, 'www.dubaimiraclegarden.com', 'dubailand.gov.ae'],
        'COMMUNITY-031' => [...$publishers, 'www.protocol.dubai.ae', 'drcwebblob.blob.core.windows.net'],
        'COMMUNITY-032' => [...$publishers, 'dubairacingclub.com', 'drcwebblob.blob.core.windows.net', 'dubailand.gov.ae'],
        'COMMUNITY-033' => [...$publishers, 'sobharealty.com', 'dubailand.gov.ae'],
        'COMMUNITY-035' => [...$publishers, 'www.damacgroup.com', 'preprod.damacproperties.com',
            'www.trumpgolfdubai.com', 'jebelalischool.org'],
        'COMMUNITY-036' => [...$publishers, 'www.difc.com'],
        'COMMUNITY-037' => [...$publishers, 'www.majidalfuttaim.com', 'www.tilalalghaf.com', 'www.rgsgd.com'],
        'COMMUNITY-038' => [...$publishers, 'www.dsc.ae'],
        'COMMUNITY-039' => [...$publishers, 'up.ae'],
        'COMMUNITY-040' => [...$publishers, 'www.dso.ae', 'dlp.dubai.gov.ae'],
        'PROJECT-004', 'PROJECT-005', 'PROJECT-006', 'PROJECT-007',
        'PROJECT-046', 'PROJECT-047' => [...$publishers, 'danubeproperties.com'],
        'PROJECT-008' => [...$publishers, 'www.protocol.dubai.ae', 'www.watg.com'],
        'PROJECT-009' => [...$publishers, 'drcwebblob.blob.core.windows.net', 'trakheesi.dubailand.gov.ae'],
        'PROJECT-011' => [...$publishers, 'omniyat.com', 'orla.omniyat.com', 'orlaupdates.omniyat.com',
            'www.dorchestercollection.com'],
        'PROJECT-015' => [...$publishers, 'mag.global', 'mag777.ae'],
        'PROJECT-016' => [...$publishers, 'mag.global', 'marriott-international.pressarea.com',
            'mresidencesbarshasouth.com'],
        'PROJECT-017', 'PROJECT-018' => [...$publishers, 'www.aldar.com'],
        'PROJECT-021' => [...$publishers, 'www.wasl.ae', 'prod-waslcdn.wasl.ae'],
        'PROJECT-023' => [...$publishers, 'www.deyaar.ae'],
        'PROJECT-026', 'PROJECT-027' => [...$publishers, 'feeds.nasdaqdubai.com'],
        'PROJECT-030' => [...$publishers, 'ecccontracting.ae'],
        'PROJECT-038' => [...$publishers, 'www.binghatti.com', 'feeds.nasdaqdubai.com'],
        'PROJECT-039' => [...$publishers, 'www.binghatti.com'],
        'PROJECT-040' => [...$publishers, 'www.binghatti.com', 'newsroom.bugatti.com'],
        'PROJECT-041' => [...$publishers, 'www.binghatti.com', 'feeds.nasdaqdubai.com',
            'media.mercedes-benz.com'],
        'PROJECT-044' => [...$publishers, 'ellingtonproperties.ae', 'app.ellingtonproperties.ae',
            'thehighbury.ellingtonproperties.ae'],
        'PROJECT-045' => [...$publishers, 'ellingtonproperties.ae', 'app.ellingtonproperties.ae', 'bsbgroup.com'],
        'PROJECT-050' => [...$publishers, 'www.aldar.com', 'www.dewan.ae'],
        'OFF-PLAN-003', 'OFF-PLAN-006' => [...$publishers, 'thehighbury.ellingtonproperties.ae'],
        'OFF-PLAN-007' => [...$publishers, 'www.select-group.ae', 'www.wasl.ae'],
        'OFF-PLAN-011' => [...$publishers, 'www.adcb.com'],
        'OFF-PLAN-013' => [...$publishers, 'u.ae', 'www.mashreq.com'],
        'OFF-PLAN-015' => [...$publishers, 'dewa.gov.ae', 'www.emiratesnbd.com'],
        'OFF-PLAN-018' => [...$publishers, 'image.info.dhre.ae'],
        'OFF-PLAN-023' => [...$publishers, 'www.protocol.dubai.ae'],
        'OFF-PLAN-024' => [...$publishers, 'ecccontracting.ae'],
        'OFF-PLAN-026' => [...$publishers, 'ellingtonproperties.ae', 'app.ellingtonproperties.ae',
            'www.binghatti.com'],
        'OFF-PLAN-030' => [...$publishers, 'danubeproperties.com'],
        'DEVELOPER-002' => [...$publishers, 'www.damacgroup.com', 'preprod.damacproperties.com'],
        'DEVELOPER-003' => [...$publishers, 'danubeproperties.com', 'ellingtonproperties.ae'],
        'DEVELOPER-004' => [...$publishers, 'ellingtonproperties.ae'],
        'DEVELOPER-005' => [...$publishers, 'dubaidesigndistrict.com'],
        'DEVELOPER-007' => [...$publishers, 'www.binghatti.com', 'feeds.nasdaqdubai.com', 'media.mercedes-benz.com'],
        'DEVELOPER-008' => [...$publishers, 'danubeproperties.com', 'maps.danubeproperties.com'],
        'DEVELOPER-009' => [...$publishers, 'azizidevelopments.com', 'www.protocol.dubai.ae'],
        'DEVELOPER-010' => [...$publishers, 'ellingtonproperties.ae', 'oceanhouse.ellingtonproperties.ae',
            'thequayside.ellingtonproperties.ae'],
        'DEVELOPER-011' => [...$publishers, 'omniyat.com', 'orla.omniyat.com', 'orlaupdates.omniyat.com',
            'lanaresidences.omniyat.com', 'www.dorchestercollection.com', 'media.dorchestercollection.com'],
        'DEVELOPER-012' => [...$publishers, 'www.select-group.ae', 'dubaimaritimecity.com'],
        'DEVELOPER-013' => [...$publishers, 'mag.global', 'www.mag.ae', 'mresidencesbarshasouth.com'],
        'DEVELOPER-014' => [...$publishers, 'www.aldar.com'],
        'DEVELOPER-016' => [...$publishers, 'www.samanadevelopers.com'],
        'DEVELOPER-017' => [...$publishers, 'www.wasl.ae', 'www.dm.gov.ae'],
        'DEVELOPER-018' => [...$publishers, 'nshamacommunity.ae'],
        'DEVELOPER-019' => [...$publishers, 'www.deyaar.ae', 'feeds.dfm.ae'],
        'DEVELOPER-020' => [...$publishers, 'feeds.nasdaqdubai.com'],
        'DEVELOPER-021' => [...$publishers, 'tigergroup.ae', 'www.tigergroup.ae'],
        'DEVELOPER-022' => [...$publishers, 'reportagegroup.com'],
        'DEVELOPER-024' => [...$publishers, 'expocitydubai.com', 'www.expocitydubai.com', 'www.dm.gov.ae',
            'www.mediaoffice.ae'],
        'DEVELOPER-025' => [...$publishers, 'mediaoffice.ae'],
        'DEVELOPER-026' => [...$publishers, 'dirc.ae', 'dubaiinvestments.com', 'feeds.dfm.ae'],
        'DEVELOPER-027' => [...$publishers, 'www.h-h.ae', 'press.fourseasons.com', 'www.fourseasons.com',
            'www.shamal.com'],
        'DEVELOPER-029' => [...$publishers, 'www.amisdevelopment.com'],
        'DEVELOPER-030' => [...$publishers, 'leosdevelopments.com'],
        'INTERNATIONAL-001' => [...$publishers, 'www.rbi.org.in'],
        'INTERNATIONAL-002' => [...$publishers, 'rbi.org.in', 'www.rbi.org.in', 'www.mashreq.com'],
        'INTERNATIONAL-003' => [...$publishers, 'rbi.org.in', 'www.rbi.org.in', 'dlp.dubai.gov.ae'],
        'INTERNATIONAL-004' => [...$publishers, 'www.rbi.org.in', 'www.icici.bank.in'],
        'INTERNATIONAL-005' => [...$publishers, 'www.mea.gov.in', 'www.cgidubai.gov.in'],
        'INTERNATIONAL-006' => [...$publishers, 'dlp.dubai.gov.ae', 'splonline.com.sa'],
        'INTERNATIONAL-008' => [...$publishers, 'rulebook.sama.gov.sa'],
        'INTERNATIONAL-009' => [...$publishers, 'www.fm.gov.om'],
        'INTERNATIONAL-011' => [...$publishers, 'dlp.dubai.gov.ae', 'www.gov.uk'],
        'INTERNATIONAL-012' => [...$publishers, 'www.gov.uk', 'www.mashreq.com'],
        'INTERNATIONAL-013' => [...$publishers, 'www.bankofengland.co.uk', 'www.fca.org.uk', 'www.gov.uk'],
        'INTERNATIONAL-014' => [...$publishers, 'www.mofa.gov.ae'],
        'INTERNATIONAL-015' => [...$publishers, 'archive.sbp.org.pk', 'www.sbp.org.pk'],
        'INTERNATIONAL-016' => [...$publishers, 'cs.mfa.gov.cn', 'www.mofa.gov.ae'],
        'INTERNATIONAL-017' => [...$publishers, 'www.safe.gov.cn'],
        'INTERNATIONAL-018' => [...$publishers, 'www.moneysense.gov.sg'],
        'INTERNATIONAL-019' => [...$publishers, 'centralbank.ae', 'www.moneysense.gov.sg'],
        'INTERNATIONAL-020' => [...$publishers, 'smart.eaa.org.hk'],
        'INTERNATIONAL-021' => [...$publishers, 'www.hkma.gov.hk'],
        'INTERNATIONAL-022' => [...$publishers, 'www.ecb.europa.eu'],
        'INTERNATIONAL-023' => [...$publishers, 'www.auswaertiges-amt.de', 'www.service-public.gouv.fr',
            'www.mofa.gov.ae'],
        'INTERNATIONAL-024' => [...$publishers, 'centralbank.ae', 'bruessel.diplo.de',
            'www.gesetze-im-internet.de', 'www.impots.gouv.fr'],
        'INTERNATIONAL-026' => [...$publishers, 'www.irs.gov'],
        'INTERNATIONAL-027' => [...$publishers, 'mofa.gov.qa', 'services.bahrain.bh', 'www.mofa.gov.ae'],
        'INTERNATIONAL-028' => [...$publishers, 'rulebook.centralbank.ae', 'www.cbk.gov.kw'],
        'INTERNATIONAL-029' => [...$publishers, 'pmo.govmu.org', 'www.mra.mu'],
        'FINANCE-001' => [...$publishers, 'rulebook.centralbank.ae', 'www.emiratesnbd.com'],
        'FINANCE-002' => [...$publishers, 'rulebook.centralbank.ae', 'www.mashreq.com'],
        'FINANCE-003' => [...$publishers, 'rulebook.centralbank.ae', 'cdn.emiratesnbd.com'],
        'FINANCE-004' => [...$publishers, 'cdn.emiratesnbd.com', 'rulebook.centralbank.ae', 'www.hsbc.ae'],
        'FINANCE-005' => [...$publishers, 'rulebook.centralbank.ae', 'www.hsbc.ae'],
        'FINANCE-006' => [...$publishers, 'rulebook.centralbank.ae', 'cdn.emiratesnbd.com', 'www.adcb.com'],
        'FINANCE-013' => [...$publishers, 'mollak.dubailand.gov.ae'],
        'FINANCE-014', 'FINANCE-015' => [...$publishers, 'icp.gov.ae', 'www.gdrfad.gov.ae', 'www.uaelegislation.gov.ae'],
        'FINANCE-016' => [...$publishers, 'dlp.dubai.gov.ae'],
        'FINANCE-017' => [...$publishers, 'rulebook.centralbank.ae'],
        'FINANCE-020' => [...$publishers, 'dlp.dubai.gov.ae', 'uaelegislation.gov.ae'],
        'READY-014', 'READY-016', 'READY-017' => [...$publishers, 'dlp.dubai.gov.ae'],
        'COMMERCIAL-001' => [...$publishers, 'www.baysquare.ae'],
        'COMMERCIAL-002' => [...$publishers, 'www.difc.com', 'assets.difc.com', 'www.dfsa.ae'],
        'COMMERCIAL-004' => [...$publishers, 'www.baysquare.ae', 'www.dm.gov.ae'],
        'COMMERCIAL-005' => [...$publishers, 'www.dubaisouth.ae'],
        'COMMERCIAL-006' => [...$publishers, 'app.invest.dubai.ae', 'dewa.gov.ae', 'dlp.dubai.gov.ae', 'www.dm.gov.ae'],
        'COMMERCIAL-007' => [...$publishers, 'app.invest.dubai.ae', 'www.dm.gov.ae'],
        'COMMERCIAL-008' => [...$publishers, 'dlp.dubai.gov.ae'],
        'COMMERCIAL-010' => [...$publishers, 'dda.gov.ae'],
        'COMMERCIAL-011' => [...$publishers, 'dlp.dubai.gov.ae'],
        'COMMERCIAL-013' => [...$publishers, 'dlp.dubai.gov.ae', 'rdc.gov.ae', 'www.dm.gov.ae'],
        'COMMERCIAL-014' => [...$publishers, 'dlp.dubai.gov.ae', 'rdc.gov.ae'],
        'COMMERCIAL-015' => [...$publishers, 'dlp.dubai.gov.ae', 'www.difc.com', 'www.dubaidet.gov.ae'],
        'COMMERCIAL-016' => [...$publishers, 'www.emiratesnbd.com'],
        'COMMERCIAL-017' => [...$publishers, 'app.invest.dubai.ae'],
        'COMMERCIAL-018' => [...$publishers, 'www.dm.gov.ae', 'www.tax.gov.ae'],
        'COMMERCIAL-019' => [...$publishers, 'dda.gov.ae', 'www.dm.gov.ae', 'www.dubaidet.gov.ae'],
        'COMMERCIAL-020' => [...$publishers, 'dlp.dubai.gov.ae'],
        'LUXURY-001' => [...$publishers, 'dlp.dubai.gov.ae', 'www.dm.gov.ae'],
        'LUXURY-002' => [...$publishers, 'dlp.dubai.gov.ae', 'omniyat.com', 'www.dorchestercollection.com'],
        'LUXURY-003' => [...$publishers, 'dlp.dubai.gov.ae', 'www.fourseasons.com'],
        'LUXURY-005' => [...$publishers, 'dlp.dubai.gov.ae'],
        'LUXURY-006' => [...$publishers, 'dlp.dubai.gov.ae', 'nakheel.sitefinity.cloud', 'www.dm.gov.ae', 'www.dubaidet.gov.ae'],
        'LUXURY-007' => [...$publishers, 'www.dubaihillsgolfclub.com'],
        'LUXURY-008' => [...$publishers, 'dlp.dubai.gov.ae', 'nakheel.sitefinity.cloud', 'www.dm.gov.ae'],
        'LUXURY-009' => [...$publishers, 'nshama.ae', 'nshamacommunity.ae'],
        'LUXURY-014' => [...$publishers, 'elib.dubaigolf.com', 'www.wasl.ae'],
        'LUXURY-016' => [...$publishers, 'cdn.in.emaar.com', 'www.ecm.ae'],
        'LUXURY-018' => [...$publishers, 'media.dorchestercollection.com', 'omniyat.com', 'www.dorchestercollection.com'],
        'LUXURY-020' => [...$publishers, 'www.ecm.ae'],
        'ROI-001' => [...$publishers, 'www.rics.org', 'ww3.rics.org'],
        'ROI-002' => [...$publishers, 'www.rics.org'],
        'ROI-004' => [...$publishers, 'www.rics.org'],
        'ROI-005' => [...$publishers, 'centralbank.ae', 'rulebook.centralbank.ae', 'www.hsbc.ae'],
        'ROI-006' => [...$publishers, 'www.rics.org'],
        'ROI-007' => [...$publishers, 'centralbank.ae', 'www.ecb.europa.eu', 'www.imf.org'],
        'ROI-008' => [...$publishers, 'www.dsc.gov.ae'],
        'ROI-016' => [...$publishers, 'www.rics.org'],
        'ROI-019' => [...$publishers, 'getstake.com', 'www.dfsa.ae'],
        'ROI-020' => [...$publishers, 'www.rics.org'],
        'COMPARISON-EVENT-002' => [...$publishers, 'www.damacgroup.com'],
        'COMPARISON-EVENT-003' => [...$publishers, 'www.binghatti.com', 'feeds.nasdaqdubai.com'],
        'COMPARISON-EVENT-006' => [...$publishers, 'www.select-group.ae'],
        'COMPARISON-EVENT-007' => [...$publishers, 'baygrove.nakheel.com', 'orla.omniyat.com', 'orlaupdates.omniyat.com'],
        'COMPARISON-EVENT-008' => [...$publishers, 'nshama.ae', 'www.deyaar.ae'],
        'COMPARISON-EVENT-009' => [...$publishers, 'www.bhomes.com'],
        'COMPARISON-EVENT-010' => [...$publishers, 'www.allsoppandallsopp.com'],
        'COMPARISON-EVENT-011' => [...$publishers, 'help.propertyfinder.ae'],
        'COMPARISON-EVENT-012' => [...$publishers, 'support.bayut.com', 'www.bayut.com'],
        'COMPARISON-EVENT-013' => [...$publishers, 'backoffice.dubailand.gov.ae', 'ipscongress.com', 'www.dwtc.com'],
        'COMPARISON-EVENT-015' => [...$publishers, 'ipscongress.com', 'strategic.ae', 'www.strategic.ae'],
        default => $publishers,
    };
    $primaryReferences = array_values(array_unique(array_filter($referenceMatches[0], static fn ($url) =>
        in_array(parse_url($url, PHP_URL_HOST), $referencePublishers, true)
    )));
    $words = str_word_count(strip_tags($draft));
    if (count($headings) < 3 || $words < 250 || !$primaryReferences || array_diff($existingEnquiryLinks, $links)) {
        throw new RuntimeException("Incomplete guide, route references or expected enquiry links for $id");
    }
    $result[$id] = ['route' => $route, 'draft_sha256' => hash('sha256', $draft),
        'source_record_sha256' => hash('sha256', $sources), 'native_blocks' => $blocks, 'words' => $words,
        'heading_levels' => $headings, 'primary_source_urls' => count($primaryReferences),
        'publisher_links_in_body' => count($external),
        'verified_existing_enquiry_links' => count($existingEnquiryLinks)];
}
echo json_encode(['status' => 'MATCHED_PRIVATE_NATIVE_GUIDES', 'wordpress' => $wp_version,
    'parser_sha256' => hash_file('sha256', $includes . '/class-wp-block-parser.php'),
    'scope_sha256' => hash('sha256', $scopeRaw),
    'native_blocks' => array_sum(array_column($result, 'native_blocks')), 'guides' => $result,
    'wordpress_writes' => 0, 'provider_requests' => 0], JSON_PRETTY_PRINT | JSON_THROW_ON_ERROR) . PHP_EOL;
