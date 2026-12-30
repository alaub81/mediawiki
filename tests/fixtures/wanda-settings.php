<?php
// Loaded only by the explicit integration-test CLI environment.
wfLoadExtension( 'Wanda' );
wfLoadExtension( 'WandaScore' );
$wgWandaLLMProvider = 'ollama';
$wgWandaLLMApiEndpoint = 'http://127.0.0.1:19081/api';
$wgWandaLLMApiKey = '';
$wgWandaLLMModel = 'fixture';
$wgWandaLLMTimeout = 5;
$realSearch = getenv( 'MW_TEST_WANDA_SEARCH' ) === '1';
$wgWandaSearchEngineUrl = $realSearch ? 'http://opensearch:9200' : 'http://127.0.0.1:19081';
$wgWandaSearchEngineIndex = $realSearch ? 'wanda_e2e' : 'fixture-index';
$wgWandaSearchCandidates = 7;
$wgWandaContextPages = 4;
$wgWandaContextMinScoreFraction = 0.4;
$wgWandaAutoReindex = false;
$wgWandaScoreAutoReview = false;
