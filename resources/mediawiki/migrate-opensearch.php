<?php
/** Rebuild this wiki's derived search data on a freshly initialized OpenSearch 3 cluster. */

use CirrusSearch\Connection;
use CirrusSearch\SearchConfig;
use MediaWiki\Extension\Wanda\EmbeddingGenerator;
use MediaWiki\Extension\Wanda\Hooks\PageIndexUpdater;
use MediaWiki\Extension\Wanda\WandaSearchEngineRequest;
use MediaWiki\Maintenance\Maintenance;
use MediaWiki\Registration\ExtensionRegistry;
use MediaWiki\Title\Title;

require_once ( getenv( 'MW_INSTALL_PATH' ) ?: '/var/www/html' ) . '/maintenance/Maintenance.php';

class OpenSearchIndexMigration extends Maintenance {

	private \Elastica\Client $client;
	private string $clusterId;
	private string $indexBase;
	private ?string $wandaIndex = null;
	private string $wandaUrl = '';

	public function __construct() {
		parent::__construct();
		$this->addDescription( 'Read-only preflight by default. --rebuild reconstructs CirrusSearch and enabled Wanda indexes on OpenSearch 3.' );
		$this->requireExtension( 'CirrusSearch' );
		$this->addOption( 'rebuild', 'Rebuild search indexes; can call the configured embedding provider' );
		$this->addOption( 'verify', 'Check the rebuilt aliases, mappings and embedding completeness without writing' );
		$this->addOption( 'confirm-cluster', 'Required with --rebuild: cluster UUID printed by preflight', false, true );
	}

	public function execute() {
		try {
			if ( $this->hasOption( 'rebuild' ) && $this->hasOption( 'verify' ) ) {
				throw new RuntimeException( 'Choose either --rebuild or --verify.' );
			}
			$searchConfig = new SearchConfig();
			$this->client = Connection::getPool( $searchConfig )->getClient();
			$this->indexBase = (string)$searchConfig->get( 'CirrusSearchIndexBaseName' );
			$this->checkIndexName( $this->indexBase );
			$this->preflight();
			if ( $this->hasOption( 'rebuild' ) ) {
				if ( $this->getOption( 'confirm-cluster' ) !== $this->clusterId ) {
					throw new RuntimeException( 'Refusing rebuild: --confirm-cluster must match the preflight cluster UUID.' );
				}
				$this->rebuild();
			}
			if ( $this->hasOption( 'rebuild' ) || $this->hasOption( 'verify' ) ) {
				$this->verify();
			} else {
				$this->output( "Preflight passed; no indexes changed and no embeddings requested.\n" );
			}
		} catch ( RuntimeException $error ) {
			$this->fatalError( $error->getMessage() );
		} catch ( Throwable $error ) {
			// Do not print connection strings, credentials or provider response bodies.
			$this->fatalError( 'Search migration failed (' . get_class( $error ) . '). Check the service logs.' );
		}
	}

	private function checkIndexName( string $name ): void {
		if ( !preg_match( '/^[a-z0-9][a-z0-9._-]*$/D', $name ) ) {
			throw new RuntimeException( 'An explicit, non-system index name without wildcards is required.' );
		}
	}

	private function cirrus( string $path, string $method = 'GET', array $body = [] ): array {
		return $this->client->request( $path, $method, $body )->getData();
	}

	private function wanda( string $path, string $method = 'GET', ?array $body = null ): array {
		$response = WandaSearchEngineRequest::send(
			$this->getServiceContainer()->getMainConfig(), $method, $this->wandaUrl . '/' . $path, $body, 30
		);
		if ( $response['code'] < 200 || $response['code'] >= 300 ) {
			throw new RuntimeException( "Wanda search request failed (HTTP {$response['code']})." );
		}
		return json_decode( $response['body'], true, 512, JSON_THROW_ON_ERROR );
	}

	private function preflight(): void {
		$banner = $this->cirrus( '' );
		$version = $banner['version']['number'] ?? '';
		if ( ( $banner['version']['distribution'] ?? '' ) !== 'opensearch' ||
			!str_starts_with( $version, '3.' ) || empty( $banner['cluster_uuid'] ) || $banner['cluster_uuid'] === '_na_' ) {
			throw new RuntimeException( 'Expected an initialized OpenSearch 3 target on an empty/recreated data volume.' );
		}
		$this->clusterId = $banner['cluster_uuid'];
		$health = $this->cirrus( '_cluster/health?wait_for_status=yellow&timeout=5s' );
		if ( !in_array( $health['status'] ?? '', [ 'yellow', 'green' ], true ) || ( $health['timed_out'] ?? true ) ) {
			throw new RuntimeException( 'The target search cluster is not ready.' );
		}
		$requiredPlugins = [ 'analysis-icu', 'cirrus-highlighter', 'opensearch-extra', 'opensearch-extra-analysis-textify' ];
		$config = $this->getServiceContainer()->getMainConfig();
		if ( ExtensionRegistry::getInstance()->isLoaded( 'Wanda' ) ) {
			$this->wandaIndex = trim( (string)$config->get( 'WandaSearchEngineIndex' ) );
			$this->checkIndexName( $this->wandaIndex );
			foreach ( [ 'content', 'general', 'titlesuggest' ] as $suffix ) {
				$alias = $this->indexBase . '_' . $suffix;
				if ( $this->wandaIndex === $alias || str_starts_with( $this->wandaIndex, $alias . '_' ) ) {
					throw new RuntimeException( 'Wanda must have a separate index from the CirrusSearch aliases and generations.' );
				}
			}
			$this->wandaUrl = rtrim( (string)$config->get( 'WandaSearchEngineUrl' ), '/' );
			if ( ( $this->wanda( '' )['cluster_uuid'] ?? '' ) !== $this->clusterId ) {
				throw new RuntimeException( 'Wanda and CirrusSearch must point to the same target cluster.' );
			}
			$requiredPlugins[] = 'opensearch-knn';
		}
		$nodes = $this->cirrus( '_nodes/plugins' )['nodes'] ?? [];
		if ( !$nodes ) {
			throw new RuntimeException( 'Cannot inspect the target node plugins.' );
		}
		foreach ( $nodes as $node ) {
			$missing = array_diff( $requiredPlugins, array_column( $node['plugins'] ?? [], 'name' ) );
			if ( $missing ) {
				throw new RuntimeException( 'Missing Wikimedia search plugins: ' . implode( ', ', $missing ) );
			}
		}
		$this->output( "OpenSearch $version; cluster UUID: {$this->clusterId}\nCirrusSearch index base: {$this->indexBase}\n" );
		$this->output( $this->wandaIndex === null ? "Wanda is disabled; its migration is skipped.\n" :
			"Wanda index: {$this->wandaIndex}; rebuild uses the configured embedding provider.\n" );
	}

	private function assertTarget(): void {
		if ( ( $this->cirrus( '' )['cluster_uuid'] ?? '' ) !== $this->clusterId ||
			( $this->wandaIndex !== null && ( $this->wanda( '' )['cluster_uuid'] ?? '' ) !== $this->clusterId ) ) {
			throw new RuntimeException( 'The target cluster changed during migration; stopping.' );
		}
	}

	private function maintenance( string $script, array $options = [] ): void {
		$this->assertTarget();
		$command = [ PHP_BINARY, MW_INSTALL_PATH . '/maintenance/run.php', $script,
			'--conf', $this->getOption( 'conf', getenv( 'MW_CONFIG_FILE' ) ?: MW_INSTALL_PATH . '/LocalSettings.php' ), ...$options ];
		$process = proc_open( $command, [ STDIN, STDOUT, STDERR ], $pipes, MW_INSTALL_PATH );
		if ( !is_resource( $process ) || proc_close( $process ) !== 0 ) {
			throw new RuntimeException( "Maintenance step failed: $script" );
		}
	}

	private function rebuild(): void {
		// Reconstruct from the MediaWiki database; never restore a 1.x index into this node.
		// A new Cirrus generation permits a safe retry without deleting unrelated indexes.
		$this->maintenance( 'CirrusSearch:UpdateSearchIndexConfig', [ '--reindexAndRemoveOk', '--indexIdentifier', 'now', '--ignoreIndexChanged' ] );
		$this->maintenance( 'CirrusSearch:ForceSearchIndex' );
		$this->maintenance( 'CirrusSearch:UpdateSuggesterIndex' );
		if ( $this->wandaIndex !== null ) {
			$this->rebuildWanda();
		}
		$this->assertTarget();
		$this->cirrus( $this->indexBase . '_content,' . $this->indexBase . '_general,' . $this->indexBase . '_titlesuggest/_refresh', 'POST' );
	}

	/** @return Generator<Title> */
	private function wikiTitles(): Generator {
		$services = $this->getServiceContainer();
		$dbr = $services->getConnectionProvider()->getReplicaDatabase();
		$lastId = 0;
		do {
			$rows = $dbr->newSelectQueryBuilder()->select( [ 'page_id', 'page_namespace', 'page_title' ] )
				->from( 'page' )->where( $dbr->expr( 'page_id', '>', $lastId ) )->orderBy( 'page_id' )->limit( 100 )
				->caller( __METHOD__ )->fetchResultSet();
			foreach ( $rows as $row ) {
				$lastId = (int)$row->page_id;
				$title = Title::makeTitleSafe( (int)$row->page_namespace, $row->page_title );
				if ( $title !== null && $title->canExist() ) {
					yield $title;
				}
			}
		} while ( $rows->numRows() === 100 );
	}

	private function rebuildWanda(): void {
		$this->assertTarget();
		$pages = $this->getServiceContainer()->getWikiPageFactory();
		$processed = 0;
		$failed = 0;
		foreach ( $this->wikiTitles() as $title ) {
			try {
				if ( !PageIndexUpdater::updateIndex( $title, $pages->newFromTitle( $title ) ) ) {
					$failed++;
				}
			} catch ( Throwable $error ) {
				$failed++;
			}
			$processed++;
			if ( $processed % 100 === 0 ) {
				$this->output( "Wanda: $processed pages processed, $failed failed.\n" );
				$this->assertTarget();
			}
		}
		$this->output( "Wanda: $processed pages processed, $failed failed.\n" );
		if ( $failed ) {
			// Upstream's --inline maintenance prints a failure count but exits zero.
			throw new RuntimeException( 'Wanda indexing was incomplete. Fix the provider/index problem and retry; unchanged pages reuse their stored vectors.' );
		}
		$this->wanda( $this->wandaIndex . '/_refresh', 'POST' );
	}

	private function verify(): void {
		$this->assertTarget();
		foreach ( [ 'content', 'general', 'titlesuggest' ] as $suffix ) {
			$alias = $this->indexBase . '_' . $suffix;
			$this->cirrus( '_alias/' . $alias );
			$count = $this->cirrus( $alias . '/_count' )['count'];
			$this->output( "$alias: $count documents.\n" );
		}
		if ( $this->wandaIndex !== null ) {
			$mapping = $this->wanda( $this->wandaIndex . '/_mapping' );
			$vector = $mapping[$this->wandaIndex]['mappings']['properties']['content_vectors']['properties']['vector'] ?? [];
			$dimensions = EmbeddingGenerator::getDimensions( $this->getServiceContainer()->getMainConfig()->get( 'WandaLLMProvider' ) );
			if ( ( $vector['type'] ?? '' ) !== 'knn_vector' || ( $vector['dimension'] ?? 0 ) !== $dimensions ) {
				throw new RuntimeException( 'The Wanda vector mapping does not match the configured provider.' );
			}
			$incomplete = $this->wanda( $this->wandaIndex . '/_count', 'GET',
				[ 'query' => [ 'bool' => [ 'must_not' => [ [ 'exists' => [ 'field' => 'content_hash' ] ] ] ] ] ] )['count'];
			if ( $incomplete > 0 ) {
				throw new RuntimeException( 'The Wanda index contains documents without a complete embedding fingerprint.' );
			}
			$count = $this->wanda( $this->wandaIndex . '/_count' )['count'];
			$expected = 0;
			$pages = $this->getServiceContainer()->getWikiPageFactory();
			foreach ( $this->wikiTitles() as $title ) {
				if ( PageIndexUpdater::resolveIndexableContent( $title, $pages->newFromTitle( $title ) ) !== null ) {
					$expected++;
				}
			}
			if ( $count !== $expected ) {
				throw new RuntimeException( "The Wanda index contains $count documents; expected $expected indexable wiki pages. Keep writers stopped and retry." );
			}
			$this->output( "{$this->wandaIndex}: $count documents; vector mapping and embedding fingerprints verified.\n" );
		}
		$this->output( "Search index verification passed. Check representative queries before restoring traffic.\n" );
	}
}

$maintClass = OpenSearchIndexMigration::class;
require_once RUN_MAINTENANCE_IF_MAIN;
