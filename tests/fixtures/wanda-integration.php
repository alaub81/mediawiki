<?php
// Evaluated by MediaWiki's maintenance runner with both real extensions loaded.
try {
$context = RequestContext::getMain();
$context->setUser( User::newFromName( getenv( 'MW_ADMIN_USER' ) ?: 'Admin' ) );
$call = static function ( array $params ) use ( $context ): array {
    $requestContext = new DerivativeContext( $context );
    $requestContext->setRequest( new \MediaWiki\Request\FauxRequest( $params, true ) );
    $api = new ApiMain( $requestContext, true );
    $api->execute();
    $data = $api->getResult()->getResultData();
    if ( isset( $data['error'] ) ) {
        throw new RuntimeException( json_encode( $data['error'] ) );
    }
    return $data;
};
$chat = $call( [ 'action' => 'wandachat', 'message' => 'Grüße aus dem Integrationstest', 'sources' => 'publicknowledge' ] );
if ( !str_contains( $chat['response'] ?? '', 'SCORE: 87' ) ) {
    throw new RuntimeException( 'Wanda did not return the local provider response: ' . json_encode( $chat ) );
}
$page = getenv( 'E2E_PAGE_TITLE' ) ?: 'E2E-Tagcloud-Test';
$result = $call( [ 'action' => 'wandascore', 'page' => $page, 'refresh' => '1' ] );
$score = $result['wandascore'] ?? [];
if ( (int)( $score['overall_score'] ?? 0 ) !== 87 || count( $score['factors'] ?? [] ) !== 5 ) {
    throw new RuntimeException( 'WandaScore used fallback scores or failed: ' . json_encode( $result ) );
}
foreach ( $score['factors'] as $factor ) {
    if ( (int)$factor['score'] !== 87 || !str_contains( $factor['details'], 'Fixture' ) ) {
        throw new RuntimeException( 'A scoring factor did not use Wanda: ' . json_encode( $factor ) );
    }
}
$requests = file( '/tmp/wanda-provider-requests.jsonl', FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES );
if ( count( $requests ) !== 6 ) {
    throw new RuntimeException( 'Expected one chat and five scoring requests, got ' . count( $requests ) );
}
$cached = $call( [ 'action' => 'wandascore', 'page' => $page ] );
if ( (int)( $cached['wandascore']['overall_score'] ?? 0 ) !== 87 ||
    count( file( '/tmp/wanda-provider-requests.jsonl' ) ) !== 6 ) {
    throw new RuntimeException( 'WandaScore cache failed or called the provider again' );
}
// Codex silently drops unknown icon names, which breaks the chat UI in the browser.
$manifest = json_decode( file_get_contents( MW_INSTALL_PATH . '/extensions/Wanda/extension.json' ), true );
$icons = [];
array_walk_recursive( $manifest, static function ( $value ) use ( &$icons ): void {
    if ( is_string( $value ) && str_starts_with( $value, 'cdxIcon' ) ) {
        $icons[$value] = true;
    }
} );
if ( !$icons ) {
    throw new RuntimeException( 'No Codex icons found in the Wanda manifest' );
}
$known = $call( [ 'action' => 'query', 'list' => 'codexicons', 'names' => implode( '|', array_keys( $icons ) ) ] );
$missing = array_diff_key( $icons, $known['query']['codexicons'] ?? [] );
if ( $missing ) {
    throw new RuntimeException( 'Unknown Codex icons requested by Wanda: ' . implode( ', ', array_keys( $missing ) ) );
}
require __DIR__ . '/wanda-utf8.php';
require __DIR__ . '/wanda-context.php';
echo 'PASS Wanda + WandaScore: authenticated chat, five factors, UTF-8 response and cache; local provider only', PHP_EOL;
} catch ( \Throwable $error ) {
    fwrite( STDERR, 'Wanda integration failed: ' . $error . PHP_EOL );
    exit( 1 );
}
