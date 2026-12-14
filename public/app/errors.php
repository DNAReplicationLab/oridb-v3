<?php
declare(strict_types=1);

/*
 * Error handling for every request (code review A4).
 *
 * One handler for every uncaught exception and every PHP warning or notice: a warning
 * becomes an exception, so a page never ships half-rendered with a warning in it, and
 * the answer is a 500 page that needs nothing from the data files (the data files may
 * be what failed). The detail goes to the server's error log, never to the visitor.
 * Under the command line (the smoke test, the static build) the detail goes to stderr
 * and the exit status is non-zero, so a build cannot pass over a broken page.
 */

if (!defined('ORIDB_ROOT')) {
    // Reached directly over HTTP (php -S, or a server that ignores .htaccess): this
    // file is a library, not a page (code review A8).
    http_response_code(404);
    exit;
}

function oridb_install_error_handling(): void
{
    set_error_handler(static function (int $no, string $msg, string $file, int $line): bool {
        // Respect the @ operator: error_reporting() excludes the error then.
        if ((error_reporting() & $no) === 0) {
            return false;
        }
        throw new ErrorException($msg, 0, $no, $file, $line);
    });
    set_exception_handler(static function (Throwable $e): void {
        oridb_fail($e);
    });
}

/** Answer an uncaught exception: logged in full, shown as a plain 500. */
function oridb_fail(Throwable $e): never
{
    $detail = get_class($e) . ': ' . $e->getMessage() . ' in ' . $e->getFile() . ':' . $e->getLine();
    if (PHP_SAPI === 'cli') {
        fwrite(STDERR, 'OriDB: ' . $detail . "\n" . $e->getTraceAsString() . "\n");
        exit(70);
    }
    error_log('OriDB: ' . $detail);
    // Discard whatever the page had printed: a half page under a 500 misleads.
    while (ob_get_level() > 0) {
        ob_end_clean();
    }
    oridb_error_response(500, 'Something went wrong',
        'The website could not answer this request. The fault has been logged; please try '
        . 'again later, or tell us at conrad@oridb.org with the address you were visiting.');
}

/** True when the request is for the JSON API, which answers errors as JSON. */
function oridb_is_api_request(): bool
{
    $script = str_replace('\\', '/', (string) ($_SERVER['SCRIPT_NAME'] ?? ''));
    // Under ErrorDocument the script is 404.php; the address asked for is REQUEST_URI.
    $uri = (string) parse_url((string) ($_SERVER['REQUEST_URI'] ?? ''), PHP_URL_PATH);

    return str_contains($script, '/api/') || str_contains($uri, '/api/');
}

/**
 * The URL path of the web root, with a trailing slash, from the script that is
 * running: "/" for /404.php or /api/origin.php, "/trial/" for /trial/404.php. Error
 * pages print it as <base href>, so their links resolve however deep the missing URL
 * was (site review R090).
 */
function oridb_base_href(): string
{
    $script = str_replace('\\', '/', (string) ($_SERVER['SCRIPT_NAME'] ?? '/'));
    $dir = rtrim(dirname($script), '/');
    // A script under api/ (or api/v1/) lives below the web root.
    $dir = (string) preg_replace('#/api(/v\d+)?$#', '', $dir);

    return $dir . '/';
}

/**
 * An error answer that reads nothing from data/: a self-contained HTML page with the
 * main menu, or a JSON object for the API.
 */
function oridb_error_response(int $status, string $title, string $message): never
{
    if (!headers_sent()) {
        http_response_code($status);
        header('Cache-Control: no-store');
    }
    if (oridb_is_api_request()) {
        if (!headers_sent()) {
            header('Content-Type: application/json; charset=utf-8');
            header('Access-Control-Allow-Origin: *');
        }
        echo json_encode(['error' => strtolower($title), 'status' => $status, 'message' => $message],
            JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES), "\n";
        exit;
    }
    if (!headers_sent()) {
        header('Content-Type: text/html; charset=utf-8');
    }
    $e = static fn (string $s): string => htmlspecialchars($s, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
    $links = ['browse.php' => 'Browse', 'search.php' => 'Search', 'guide.php' => 'Guide',
              'methods.php' => 'Methods', 'studies.php' => 'Studies', 'datahub.php' => 'Data hub',
              'downloads.php' => 'Downloads'];
    // The stylesheet is a static file, versioned by its content as Data::asset() does
    // (without Data, which reads the release); the inline rules keep the page readable
    // if it is missing too.
    $cssFile = (defined('ORIDB_ROOT') ? ORIDB_ROOT : dirname(__DIR__)) . '/assets/style.css';
    $cssHash = is_readable($cssFile) ? substr((string) md5_file($cssFile), 0, 8) : '';
    $css = 'assets/style.css' . ($cssHash !== '' ? '?v=' . $cssHash : '');
    echo '<!DOCTYPE html>' . "\n" . '<html lang="en-GB"><head><meta charset="utf-8">'
        . '<meta name="viewport" content="width=device-width, initial-scale=1">'
        . '<meta name="robots" content="noindex, nofollow">'
        . '<base href="' . $e(oridb_base_href()) . '">'
        . '<title>' . $e($title) . ' &middot; OriDB</title>'
        . '<link rel="stylesheet" href="' . $e($css) . '">'
        . '<style>body{font-family:system-ui,sans-serif}main{max-width:48rem;margin:2rem auto;padding:0 1rem}</style>'
        . '</head><body>'
        . '<header class="site"><div class="wrap"><a class="brand" href="index.php">OriDB</a>'
        . '<nav aria-label="Main menu">';
    foreach ($links as $href => $label) {
        echo '<a href="' . $e($href) . '">' . $e($label) . '</a>';
    }
    echo '</nav></div></header>'
        . '<main id="main" class="wrap"><h1>' . $e($title) . '</h1><p>' . $e($message) . '</p>'
        . '<p class="small muted">HTTP ' . $status . '</p></main></body></html>' . "\n";
    exit;
}

/**
 * A query parameter given twice in array form (?id[]=a) is never meaningful here.
 * Refused once, for every page and endpoint, rather than each page casting an array
 * to the string "Array" with a warning (code review A10).
 */
function oridb_reject_array_parameters(): void
{
    foreach ($_GET as $k => $v) {
        if (!is_string($v)) {
            oridb_error_response(400, 'Bad request', "Parameter '{$k}' must be given once, as a single value.");
        }
    }
}
