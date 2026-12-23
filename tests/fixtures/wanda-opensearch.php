<?php
// Exercise real Wanda indexing and vector retrieval on CirrusSearch's OpenSearch.
try {
$config = \MediaWiki\MediaWikiServices::getInstance()->getMainConfig();
$index = $config->get( 'WandaSearchEngineIndex' );
if ( $index !== 'wanda_e2e' || $config->get( 'WandaSearchEngineUrl' ) !== 'http://opensearch:9200' ) {
    throw new RuntimeException( 'Real OpenSearch fixture was not selected' );
}
$request = static function ( string $path, string $method = 'GET' ): array {
    $ch = curl_init( 'http://opensearch:9200/' . $path );
    curl_setopt_array( $ch, [ CURLOPT_RETURNTRANSFER => true, CURLOPT_CUSTOMREQUEST => $method, CURLOPT_TIMEOUT => 15 ] );
    $body = curl_exec( $ch );
    $code = curl_getinfo( $ch, CURLINFO_HTTP_CODE );
    if ( $code < 200 || $code >= 300 ) {
        throw new RuntimeException( "OpenSearch $method $path failed ($code): $body" );
    }
    return json_decode( $body, true, 512, JSON_THROW_ON_ERROR );
};
$title = \MediaWiki\Title\Title::newFromText( getenv( 'E2E_PAGE_TITLE' ) ?: 'E2E-Tagcloud-Test' );
$page = \MediaWiki\MediaWikiServices::getInstance()->getWikiPageFactory()->newFromTitle( $title );
if ( !\MediaWiki\Extension\Wanda\Hooks\PageIndexUpdater::updateIndex( $title, $page ) ) {
    throw new RuntimeException( 'Wanda could not index the test page in OpenSearch' );
}
$request( "$index/_refresh", 'POST' );
$mapping = $request( "$index/_mapping" );
$vector = $mapping[$index]['mappings']['properties']['content_vectors']['properties']['vector'] ?? [];
if ( ( $vector['type'] ?? '' ) !== 'knn_vector' || ( $vector['dimension'] ?? 0 ) !== 1024 ) {
    throw new RuntimeException( 'Wanda did not create an OpenSearch vector mapping' );
}
$discovery = new \MediaWiki\Extension\Wanda\WandaSemanticDiscovery();
// Call vector search directly so a BM25 fallback cannot hide an incompatible script.
$search = new ReflectionMethod( $discovery, 'vectorSearch' );
$hits = $search->invoke( $discovery, 'http://opensearch:9200', $index, array_fill( 0, 1024, 0.1 ), 10, 1.7, 15 );
if ( !in_array( $title->getPrefixedText(), array_column( array_column( $hits, '_source' ), 'title' ), true ) ||
    abs( ( $hits[0]['_score'] ?? 0 ) - 2.0 ) > 0.001 ) {
    throw new RuntimeException( 'Wanda vector search failed to retrieve the indexed page with cosine score 2' );
}
$request( $index, 'DELETE' );
echo 'PASS Wanda 4: shared OpenSearch, real page indexing, knn_vector mapping and cosine vector retrieval', PHP_EOL;
} catch ( \Throwable $error ) {
    fwrite( STDERR, 'Wanda OpenSearch integration failed: ' . $error . PHP_EOL );
    exit( 1 );
}
