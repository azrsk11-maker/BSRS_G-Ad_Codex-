<?php
/** Synthetic WordPress and SQL boundaries using the tracked review copy. */

define('ARRAY_A', 'ARRAY_A');
require __DIR__ . '/capture_native_privacy_notices.php';

use const BSRE\OffplanPrivacyCapture\APPROVAL_SCHEMA;
use const BSRE\OffplanPrivacyCapture\CAPTURE_SCHEMA;
use const BSRE\OffplanPrivacyCapture\FORWARD_SHA256;
use const BSRE\OffplanPrivacyCapture\MAX_APPROVAL_BYTES;
use const BSRE\OffplanPrivacyCapture\MAX_CONTENT_BYTES;
use const BSRE\OffplanPrivacyCapture\NOTICE_ROUTES;
use const BSRE\OffplanPrivacyCapture\ORIGIN;
use function BSRE\OffplanPrivacyCapture\capture_read_only_snapshot;
use function BSRE\OffplanPrivacyCapture\read_approval_file;

function is_multisite() { return false; }
function wp_using_ext_object_cache() { return false; }
function home_url() { return ORIGIN; }
function get_page_uri($post) { return $post->post_name; }
function get_permalink($post) {
    return ($GLOBALS['permalink_origin'] ?? ORIGIN) . '/' . get_page_uri($post) . '/';
}

#[AllowDynamicProperties]
class WP_Post {
    public function __construct($fields) {
        foreach ($fields as $field => $value) {
            $this->$field = $value;
        }
    }
}

function check($condition, string $message): void {
    if (!$condition) {
        throw new LogicException($message);
    }
}

function private_review_block(string $locale, string $variant): string {
    $directory = __DIR__ . '/privacy-addendum';
    $base = file_get_contents($directory . '/NOTICE_BASE.' . $locale . '.html');
    $section = file_get_contents($directory . '/NOTICE_ADDENDUM.' . $locale . '.' . $variant . '.html');
    $lines = preg_split('/(?<=\n)/', $section, -1, PREG_SPLIT_NO_EMPTY);
    $disclosure = implode('', array_map(static function (string $line): string { return '  ' . $line; }, $lines));
    return "<!-- wp:html -->\n" . str_replace("  <!-- BSRE_OPTIONAL_MEASUREMENT -->\n", $disclosure, $base)
        . '<!-- /wp:html -->';
}

final class SyntheticNoticeDatabase {
    public $options = 'fixture_options';
    public $posts = 'fixture_posts';
    public $postmeta = 'fixture_postmeta';
    public $last_error = '';
    public $actions = [];
    public $queried_notice_ids = [];
    public $transaction = false;
    private $rows;
    private $scenario;
    private $args;

    public function __construct(array $rows, string $scenario = '') {
        $this->rows = $rows;
        $this->scenario = $scenario;
    }

    public function prepare($query, ...$args) {
        $this->args = $args;
        return $query;
    }

    public function query($query) {
        $this->actions[] = $query;
        if ($query === 'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ') {
            return 0;
        }
        if ($query === 'START TRANSACTION READ ONLY, WITH CONSISTENT SNAPSHOT') {
            $this->transaction = true;
            return 0;
        }
        if ($query === 'ROLLBACK') {
            $this->transaction = false;
            return 0;
        }
        throw new LogicException('Unexpected SQL control statement.');
    }

    public function get_var($query) {
        if ($query === 'SELECT @@in_transaction') {
            return $this->transaction && $this->scenario !== 'ended' ? '1' : '0';
        }
        if ($query === 'SELECT CONNECTION_ID()') {
            return $this->transaction && $this->scenario === 'reconnected' ? '42' : '40';
        }
        throw new LogicException('Unexpected SQL variable read.');
    }

    public function get_results($query, $format) {
        check($this->transaction && $format === ARRAY_A, 'Query ran outside the typed snapshot.');
        if (str_contains($query, 'FROM information_schema.TABLES')) {
            check($this->args === [$this->posts, $this->postmeta, $this->options], 'Extra tables were inspected.');
            return [
                ['ENGINE' => $this->scenario === 'nontransactional' ? 'MyISAM' : 'InnoDB'],
                ['ENGINE' => 'InnoDB'], ['ENGINE' => 'InnoDB'],
            ];
        }
        if (str_contains($query, 'FROM fixture_options')) {
            check($query === "SELECT option_value FROM fixture_options WHERE option_name='home' LIMIT 2",
                'Additional settings were queried.');
            return [['option_value' => $this->scenario === 'wrong_home' ? ORIGIN . '/wrong' : ORIGIN]];
        }
        if (str_contains($query, 'FROM fixture_posts')) {
            [$id, $slug, $maximum, $pin] = $this->args;
            $this->queried_notice_ids[] = $id;
            $row = $this->rows[$id] ?? null;
            check($row !== null && $row['post_name'] === $slug && $maximum === MAX_CONTENT_BYTES
                && hash('sha256', $row['post_content']) === $pin
                && str_contains($query, "BINARY post_type='page' AND BINARY post_status='publish'")
                && str_contains($query, 'post_parent=0 AND OCTET_LENGTH(post_password)=0')
                && !str_contains($query, 'post_password,')
                && str_contains($query, 'OCTET_LENGTH(post_content) BETWEEN 1 AND %d')
                && str_contains($query, 'SHA2(CAST(post_content AS BINARY), 256)=%s LIMIT 2'),
                'Notice read was not limited to the exact candidate identity and content hash.');
            if ($this->scenario === 'protected_or_unpublished') {
                return [];
            }
            if ($this->scenario === 'changed_bytes') {
                $row['post_content'] .= 'Synthetic unauthorized content';
            }
            return [$row];
        }
        if (str_contains($query, 'FROM fixture_postmeta')) {
            check(in_array($this->args[0], $this->queried_notice_ids, true)
                && str_contains($query, "BINARY meta_key='_wp_page_template' LIMIT 2"),
                'Unrelated post metadata was selected.');
            if ($this->scenario === 'duplicate_template') {
                return [['is_default' => '1'], ['is_default' => '1']];
            }
            return [['is_default' => $this->scenario === 'custom_template' ? '0' : '1']];
        }
        throw new LogicException('Unexpected SQL query.');
    }
}

$scope = str_repeat('f', 64);
$approval = [
    'schema' => APPROVAL_SCHEMA, 'site_origin' => ORIGIN, 'scope_sha256' => $scope,
    'forward_archive_sha256' => FORWARD_SHA256, 'routes' => ['/enquire/off-plan/' => ['page_id' => 26751]],
];
$registered = [];
$posts = [];
$urls = [];
$id = 900;
foreach (NOTICE_ROUTES as $path => [$locale, $slug, $variant, $pin]) {
    ++$id;
    $url = ORIGIN . '/' . $slug . '/';
    $urls[$path] = $url;
    $registered[$path] = $id;
    $approval['routes'][$path] = [
        'page_id' => $id - 100, 'locale' => $locale, 'privacy_url' => $url, 'notice_page_id' => $id,
        'notice_block_sha256' => $pin, 'notice_variant' => $variant,
    ];
    $block = private_review_block($locale, strtolower(str_replace('_', '-', $variant)));
    check(hash('sha256', $block) === $pin, 'Fixture must reproduce the exact pinned editor block.');
    $posts[$id] = ['ID' => (string) $id, 'post_type' => 'page', 'post_status' => 'publish', 'post_parent' => '0',
        'post_name' => $slug, 'post_content' => $block];
}
$raw = json_encode($approval, JSON_UNESCAPED_SLASHES | JSON_THROW_ON_ERROR);
$file = tempnam(sys_get_temp_dir(), 'bsre-approval-fixture-');
check(is_string($file), 'Temporary approval fixture is unavailable.');
try {
    check(file_put_contents($file, $raw . "\n") !== false && read_approval_file([$file]) === $raw . "\n",
        'The CLI reader must preserve the exact private approval file bytes.');
    check(file_put_contents($file, str_repeat('x', MAX_APPROVAL_BYTES + 1)) === MAX_APPROVAL_BYTES + 1,
        'Oversized approval fixture is unavailable.');
    try {
        read_approval_file([$file]);
        throw new LogicException('Expected oversized private approval to hold.');
    } catch (RuntimeException $error) {
        check($error->getMessage() === 'Approval exceeds the capture bound.', 'Approval bound failed.');
    }
} finally {
    unlink($file);
}
$db = new SyntheticNoticeDatabase($posts);
$capture = capture_read_only_snapshot($db, $raw, $registered, 26761);
check($capture['schema'] === CAPTURE_SCHEMA && $capture['site_origin'] === ORIGIN
    && $capture['scope_sha256'] === $scope && $capture['forward_archive_sha256'] === FORWARD_SHA256
    && $capture['approved_privacy_sha256'] === hash('sha256', $raw)
    && preg_match('/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/D', $capture['captured_at_utc']) === 1,
    'Capture lost the reviewed provenance, scope or exact approval hash.');
check(array_keys($capture['native_notice_readbacks']) === array_values($urls)
    && $db->queried_notice_ids === array_values($registered), 'Query or output exceeded the approved notice roster.');
foreach ($urls as $path => $url) {
    $row = $posts[$registered[$path]];
    check($capture['native_notice_readbacks'][$url] === [
        'page_id' => (int) $row['ID'], 'post_type' => 'page', 'post_status' => 'publish', 'post_parent' => 0,
        'post_password' => '', 'post_name' => $row['post_name'], 'page_template' => '', 'page_uri' => $row['post_name'],
        'permalink' => $url, 'post_content' => $row['post_content'],
    ], 'Selected native notice projection differs from the release verifier shape.');
}
check($db->actions === [
    'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ', 'START TRANSACTION READ ONLY, WITH CONSISTENT SNAPSHOT', 'ROLLBACK',
] && !$db->transaction, 'Unexpected transaction controls.');

$german = '/off-plan-dubai-de-de/';
$subset = $approval;
$subset['routes'] = array_intersect_key($subset['routes'], [$german => true, '/enquire/off-plan/' => true]);
$db = new SyntheticNoticeDatabase($posts);
$partial = capture_read_only_snapshot($db, json_encode($subset), $registered, 26761);
check(array_keys($partial['native_notice_readbacks']) === [$urls[$german]]
    && $db->queried_notice_ids === [$registered[$german]], 'Unselected configured notices were queried.');

foreach ([
    'nontransactional' => 'Expected transactional WordPress tables',
    'wrong_home' => 'Native WordPress site origin differs',
    'protected_or_unpublished' => 'Published native notice identity',
    'changed_bytes' => 'Published native notice identity',
    'duplicate_template' => 'Expected one default page template',
    'custom_template' => 'Expected one default page template',
    'off_origin_permalink' => 'Native notice URI or permalink differs',
    'reconnected' => 'Database snapshot ended',
    'ended' => 'Database snapshot ended',
] as $scenario => $expected) {
    $failed = new SyntheticNoticeDatabase($posts, $scenario);
    $GLOBALS['permalink_origin'] = $scenario === 'off_origin_permalink' ? 'https://example.invalid' : ORIGIN;
    try {
        capture_read_only_snapshot($failed, $raw, $registered, 26761);
        throw new LogicException('Expected the native capture to hold.');
    } catch (RuntimeException $error) {
        check(str_starts_with($error->getMessage(), $expected)
            && !str_contains($error->getMessage(), 'Synthetic unauthorized content')
            && !$failed->transaction && end($failed->actions) === 'ROLLBACK', 'Snapshot held at the wrong boundary.');
    }
}

foreach ([
    ['privacy_url', $urls[$german] . '#fragment'], ['notice_block_sha256', str_repeat('a', 64)],
    ['notice_variant', 'INTAKE_ONLY'], ['notice_page_id', 26761], ['page_id', $registered[$german]],
] as [$field, $value]) {
    $invalid = $approval;
    $invalid['routes'][$german][$field] = $value;
    try {
        capture_read_only_snapshot(new SyntheticNoticeDatabase($posts), json_encode($invalid), $registered, 26761);
        throw new LogicException('Expected the private selection to hold.');
    } catch (RuntimeException $error) {
        check(str_starts_with($error->getMessage(), 'The approved localized notice scope'), 'Wrong selection failure.');
    }
}

foreach ([[], $registered + ['/off-plan-dubai-en-de/' => $registered[$german]]] as $invalid_registration) {
    $db = new SyntheticNoticeDatabase($posts);
    try {
        capture_read_only_snapshot($db, $raw, $invalid_registration, 26761);
        throw new LogicException('Expected unbound localized notices to hold.');
    } catch (RuntimeException $error) {
        check(str_contains($error->getMessage(), 'unique native registration') && $db->actions === [],
            'Unregistered or ambiguously registered IDs reached the database snapshot.');
    }
}

echo "Native localized privacy capture fixture passed\n";
