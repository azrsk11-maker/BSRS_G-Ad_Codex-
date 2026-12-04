<?php
namespace BSRE\ServiceDraftPreview;

if (!defined('ABSPATH')) { http_response_code(404); exit; }

const PREFIX = "<?php\nif (!defined('ABSPATH')) { http_response_code(404); exit; }\n?>\n";

function enabled(): bool {
    return wp_get_environment_type() === 'local'
        && defined('BSRE_ISOLATED_SERVICE_PREVIEW_ENABLED') && BSRE_ISOLATED_SERVICE_PREVIEW_ENABLED === true
        && defined('WP_HTTP_BLOCK_EXTERNAL') && WP_HTTP_BLOCK_EXTERNAL === true
        && defined('DISABLE_WP_CRON') && DISABLE_WP_CRON === true;
}

function registry(): array {
    static $registry;
    return $registry ??= require __DIR__ . '/bsre-service-review/registry.php';
}

function bound_subject(int $id): ?string {
    if ($id < 1 || !enabled()) return null;
    $ids = get_option('bsre_service_review_draft_ids_v1', []);
    if (!is_array($ids)) return null;
    $matches = array_keys($ids, $id, true);
    if (count($matches) !== 1 || !is_string($matches[0]) || !isset(registry()['subjects'][$matches[0]])) return null;
    return $matches[0];
}

function document(int $id): ?string {
    $subject = bound_subject($id);
    if ($subject === null || !in_array($_SERVER['REQUEST_METHOD'] ?? '', ['GET', 'HEAD'], true)
        || ($_SERVER['REQUEST_URI'] ?? '') !== "/?page_id=$id&preview=true"
        || !is_page() || !is_preview() || (int) get_queried_object_id() !== $id
        || !current_user_can('edit_post', $id)) return null;

    $row = registry()['subjects'][$subject];
    $post = get_post($id);
    if (!$post || $post->post_status !== 'draft' || $post->post_type !== 'page' || (int) $post->post_parent !== 0
        || $post->post_password !== '' || $post->post_name !== $row['slug'] || get_page_uri($post) !== $row['slug']
        || get_page_template_slug($post) !== '' || get_post_meta($id, 'bsre_review_service_locale', false) !== [$subject]
        || hash('sha256', $post->post_title) !== $row['title'] || hash('sha256', $post->post_content) !== $row['body']) return null;

    $raw = @file_get_contents(__DIR__ . '/bsre-service-review/' . $row['slug'] . '.php', false, null, 0, 40100);
    if (!is_string($raw) || !str_starts_with($raw, PREFIX)) return null;
    $page = substr($raw, strlen(PREFIX));
    return hash('sha256', $page) === $row['html'] ? $page : null;
}

add_action('template_redirect', function (): void {
    if (!enabled()) return;
    $id = (int) get_queried_object_id();
    if ($id < 1 && isset($_GET['page_id']) && is_string($_GET['page_id']) && ctype_digit($_GET['page_id'])) {
        $id = (int) $_GET['page_id'];
    }
    if (bound_subject($id) === null) return;
    $page = document($id);
    nocache_headers();
    header('X-Robots-Tag: noindex, nofollow');
    header('X-Content-Type-Options: nosniff');
    header('Referrer-Policy: no-referrer');
    $style = registry()['style'];
    header("Content-Security-Policy: default-src 'none'; style-src 'sha256-$style'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'");
    header('Content-Type: text/html; charset=UTF-8');
    status_header($page === null ? 404 : 200);
    if ($page !== null && ($_SERVER['REQUEST_METHOD'] ?? '') === 'GET') echo $page;
    exit;
}, -9999);
