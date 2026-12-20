#!/usr/bin/env bash
# Exercise the Composer dependency used by ExternalData's HTML parser.
set -euo pipefail
{
  printf 'eval(stream_get_contents(STDIN));\n'
  cat <<'PHP'
try {
$converter = new \Symfony\Component\CssSelector\CssSelectorConverter();
$xpath = $converter->toXPath('div.e2e[data-test="ready"]');
$document = new DOMDocument();
$document->loadHTML('<div class="e2e" data-test="ready">ExternalData dependency works</div>');
$nodes = (new DOMXPath($document))->query($xpath);
if ($nodes->length !== 1 || $nodes->item(0)->textContent !== 'ExternalData dependency works') {
    throw new RuntimeException('ExternalData CSS selector dependency failed');
}
echo 'PASS ExternalData Composer autoloading and CSS selection', PHP_EOL;
} catch (\Throwable $error) { fwrite(STDERR, (string)$error); exit(1); }
PHP
} | docker compose exec -T mediawiki php maintenance/run.php eval
