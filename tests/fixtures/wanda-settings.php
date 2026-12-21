<?php
// Loaded only by the explicit integration-test CLI environment.
wfLoadExtension( 'Wanda' );
wfLoadExtension( 'WandaScore' );
$wgWandaLLMProvider = 'ollama';
$wgWandaLLMApiEndpoint = 'http://127.0.0.1:19081/api';
$wgWandaLLMApiKey = '';
$wgWandaLLMModel = 'fixture';
$wgWandaLLMTimeout = 5;
$wgWandaSearchEngineUrl = 'http://127.0.0.1:19081';
$wgWandaSearchEngineIndex = 'fixture-index';
$wgWandaSearchCandidates = 7;
$wgWandaAutoReindex = false;
$wgWandaScoreAutoReview = false;
