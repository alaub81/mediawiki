<?php
// Deterministic local Ollama fixture. Receives synthetic CI content only.
header( 'Content-Type: application/json' );
if ( $_SERVER['REQUEST_METHOD'] === 'GET' ) {
    echo '{"ready":true}';
    return;
}
$request = json_decode( file_get_contents( 'php://input' ), true, 512, JSON_THROW_ON_ERROR );
if ( $_SERVER['REQUEST_URI'] === '/api/embed' ) {
    if ( is_file( '/tmp/wanda-fixture-embedding-failure' ) ) {
        http_response_code( 503 );
        echo '{"error":"Deliberate migration-test embedding failure"}';
        return;
    }
    echo json_encode( [ 'embeddings' => [ array_fill( 0, 1024, 0.1 ) ] ], JSON_THROW_ON_ERROR );
    return;
}
if ( $_SERVER['REQUEST_URI'] === '/fixture-index/_search' ) {
    file_put_contents( '/tmp/wanda-search-requests.jsonl', json_encode( $request, JSON_THROW_ON_ERROR ) . "\n", FILE_APPEND );
    if ( is_file( '/tmp/wanda-fixture-hits.json' ) ) {
        $hits = json_decode( file_get_contents( '/tmp/wanda-fixture-hits.json' ), true, 512, JSON_THROW_ON_ERROR );
        $kind = isset( $request['query']['nested'] ) ? 'vector' : 'keyword';
        echo json_encode( [ 'hits' => [ 'hits' => $hits[$kind] ] ], JSON_THROW_ON_ERROR );
        return;
    }
    echo '{"hits":{"hits":[]}}';
    return;
}
if ( $_SERVER['REQUEST_URI'] !== '/api/generate' ) {
    http_response_code( 400 );
    echo '{"error":"Unexpected provider endpoint"}';
    return;
}
if ( ( $request['model'] ?? '' ) !== 'fixture' || !is_string( $request['prompt'] ?? null ) ) {
    http_response_code( 400 );
    echo '{"error":"Unexpected model or prompt"}';
    return;
}
file_put_contents( '/tmp/wanda-provider-requests.jsonl', json_encode( $request, JSON_THROW_ON_ERROR ) . "\n", FILE_APPEND );
echo json_encode( [
    'model' => 'fixture', 'done' => true,
    'response' => 'SCORE: 87 DETAILS: Fixture bestätigt Grüße und geprüfte Inhalte.',
    'prompt_eval_count' => 7, 'eval_count' => 5
], JSON_THROW_ON_ERROR | JSON_UNESCAPED_UNICODE );
