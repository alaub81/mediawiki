<?php
// Page selection for the chat context, using the same loopback fixture as wanda-utf8.php.
use MediaWiki\Extension\Wanda\WandaSemanticDiscovery;

$manifest = json_decode( file_get_contents( MW_INSTALL_PATH . '/extensions/Wanda/extension.json' ), true, 512, JSON_THROW_ON_ERROR );
if ( ( $manifest['config']['WandaContextPages'] ?? null ) !== 3 ||
    ( $manifest['config']['WandaContextMinScoreFraction'] ?? null ) !== 0.55 ) {
    throw new RuntimeException( 'Wanda context defaults changed' );
}
// "Both" leads both searches, every other page is found by one of them only.
$ranking = WandaSemanticDiscovery::fuseScores( [ [ 'Both', 'V1', 'V2' ], [ 'Both', 'K1', 'K2' ] ] );
if ( WandaSemanticDiscovery::selectContextTitles( $ranking, 3, 0.55 ) !== [ 'Both' ] ) {
    throw new RuntimeException( 'The default context selection differs from upstream' );
}

$hit = static fn ( string $title, float $score, string $text ): array => [
    '_score' => $score, '_source' => [ 'title' => $title, 'content' => $text ]
];
$long = 'X' . str_repeat( 'ä', 20000 );
file_put_contents( '/tmp/wanda-fixture-hits.json', json_encode( [
    'vector' => [ $hit( 'Both', 1.8, $long ), $hit( 'V1', 1.79, 'text V1' ), $hit( 'V2', 1.78, 'text V2' ) ],
    'keyword' => [ $hit( 'Both', 9, $long ), $hit( 'K1', 8, 'text K1' ), $hit( 'K2', 7, 'text K2' ) ],
], JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE ) );
try {
    // Through APIChat, so that the configured page limit is really passed on.
    $module = new \MediaWiki\Extension\Wanda\APIChat( new ApiMain( $context, true ), 'wandachat' );
    $result = ( new ReflectionMethod( $module, 'queryElasticsearch' ) )->invoke( $module, 'context regression' );
} finally {
    unlink( '/tmp/wanda-fixture-hits.json' );
}
if ( ( $result['titles'] ?? null ) !== [ 'Both', 'V1', 'K1', 'V2' ] ) {
    throw new RuntimeException( 'WandaContextPages=4 was ignored: ' . json_encode( $result['titles'] ?? null ) );
}
$text = $result['content'];
if ( strlen( $text ) > $context->getConfig()->get( 'WandaMaxContextChars' ) ||
    !str_contains( $text, '[...truncated...]' ) || !str_contains( $text, 'text V2' ) ||
    !mb_check_encoding( $text, 'UTF-8' ) ) {
    throw new RuntimeException( 'A long page pushed other pages out of the Wanda context' );
}
echo 'PASS Wanda context: page limit, single-search hits and fair truncation', PHP_EOL;
