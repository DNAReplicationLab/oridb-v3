<?php
declare(strict_types=1);

/*
 * Router for PHP's built-in web server, which ignores .htaccess:
 *
 *   php -S localhost:8080 -t public bin/dev_router.php
 *
 * It does what public/.htaccess does on the host: app/ and data/ are never served
 * (code review A8), hidden files are never served, and a missing URL gets 404.php.
 * Everything else is served as the built-in server would.
 */

$path = rawurldecode((string) parse_url((string) ($_SERVER['REQUEST_URI'] ?? '/'), PHP_URL_PATH));
$root = (string) ($_SERVER['DOCUMENT_ROOT'] ?? '');
$notFound = static function () use ($root): bool {
    $_SERVER['SCRIPT_NAME'] = '/404.php';
    $_SERVER['SCRIPT_FILENAME'] = $root . '/404.php';
    require $root . '/404.php';

    return true;
};
if (preg_match('#^/(app|data)(/|$)#', $path) === 1 || preg_match('#/\.#', $path) === 1) {
    return $notFound();
}
if ($path === '/' || is_file($root . $path) || is_file($root . rtrim($path, '/') . '/index.php')) {
    return false;
}

return $notFound();
