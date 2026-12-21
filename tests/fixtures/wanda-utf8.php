<?php
// Runs after the joint Wanda/WandaScore API/cache checks, using the same loopback fixture.
$readLastRequest = static function ( string $path ): array {
    $lines = file( $path, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES );
    if ( !$lines ) {
        throw new RuntimeException( 'No fixture request recorded: ' . $path );
    }
    return json_decode( end( $lines ), true, 512, JSON_THROW_ON_ERROR );
};
$module = new \MediaWiki\Extension\Wanda\APIChat( new ApiMain( $context, true ), 'wandachat' );
$generate = new ReflectionMethod( $module, 'generateLLMResponse' );
// Every budget is even; the leading ASCII byte makes substr() split the last ä.
foreach ( [ 'Cargo' => 8, 'Wikidata' => 9, 'RAG' => 10, 'SMW' => 12 ] as $source => $argument ) {
    $args = [ 'UTF-8 boundary regression', '', true, [], 'en', 'en', [], true, '', '', '', '', '', '' ];
    $args[$argument] = 'X' . str_repeat( 'ä', 6000 );
    $answer = $generate->invokeArgs( $module, $args );
    $request = $readLastRequest( '/tmp/wanda-provider-requests.jsonl' );
    $prompt = $request['prompt'];
    if ( !str_contains( $answer['text'] ?? '', 'SCORE: 87' ) ||
        !str_contains( $prompt, '[...truncated...]' ) ||
        !mb_check_encoding( $prompt, 'UTF-8' ) || str_contains( $prompt, "\u{FFFD}" ) ) {
        throw new RuntimeException( "UTF-8 truncation failed for $source" );
    }
}
// Bad input must be substituted at the JSON boundary rather than losing the request.
$client = new \MediaWiki\Extension\Wanda\LLMClient(
    'ollama', 'fixture', '', 'http://127.0.0.1:19081/api', 5
);
$answer = $client->complete( "JSON regression: \xC3-end", 100, 0.0 );
$request = $readLastRequest( '/tmp/wanda-provider-requests.jsonl' );
if ( !str_contains( $answer ?? '', 'SCORE: 87' ) || !str_contains( $request['prompt'], "\u{FFFD}-end" ) ) {
    throw new RuntimeException( 'LLM JSON invalid UTF-8 substitution failed' );
}

$discovery = new \MediaWiki\Extension\Wanda\WandaSemanticDiscovery( $context );
$discovery->queryChat( 'candidate regression Grüße', 3 );
$queries = file( '/tmp/wanda-search-requests.jsonl', FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES );
if ( count( $queries ) !== 2 ) {
    throw new RuntimeException( 'Expected both vector and keyword searches' );
}
foreach ( $queries as $query ) {
    $body = json_decode( $query, true, 512, JSON_THROW_ON_ERROR );
    if ( $body['size'] !== 7 ) {
        throw new RuntimeException( 'WandaSearchCandidates=7 was ignored' );
    }
}
$manifest = json_decode( file_get_contents( $context->getConfig()->get( 'ExtensionDirectory' ) . '/Wanda/extension.json' ), true, 512, JSON_THROW_ON_ERROR );
if ( ( $manifest['config']['WandaSearchCandidates'] ?? null ) !== 10 ) {
    throw new RuntimeException( 'WandaSearchCandidates default changed' );
}
$post = new ReflectionMethod( $discovery, 'post' );
$post->invoke( $discovery, 'http://127.0.0.1:19081/fixture-index/_search', [
    'size' => 7, 'query' => [ 'term' => [ 'text' => "Search JSON: \xC3-end" ] ]
], 5 );
$query = $readLastRequest( '/tmp/wanda-search-requests.jsonl' );
if ( !str_contains( $query['query']['term']['text'], "\u{FFFD}-end" ) ) {
    throw new RuntimeException( 'Search JSON invalid UTF-8 substitution failed' );
}
echo 'PASS Wanda UTF-8: four truncation boundaries, LLM/search JSON substitution and candidate pool override', PHP_EOL;
