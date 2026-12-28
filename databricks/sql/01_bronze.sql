-- Bronze: every raw line the sync Lambda landed in the volume, loaded once.
--
-- Each file under /Volumes/football/bronze/raw/<kind>/sync=<run>/part-NNNN.json.gz is
-- gzipped NDJSON, one line per S3 object: {kind, s3_key, league, season, fixture_id,
-- fetched_at, doc}. COPY INTO remembers which files it has loaded, so re-running loads
-- nothing twice. Bronze keeps every version (re-fetches, duplicates from a retried
-- sync); silver picks the latest.

CREATE TABLE IF NOT EXISTS football.bronze.api_football_raw (
  kind        STRING    COMMENT 'fixture_detail (one match) or fixtures_index (a league-season fixture list)',
  s3_key      STRING    COMMENT 'source object in the AWS raw bucket, relative to raw/',
  league      INT,
  season      INT       COMMENT 'start year: 2025 = 2025-26',
  fixture_id  BIGINT    COMMENT 'null for fixtures_index',
  fetched_at  TIMESTAMP COMMENT 'when the API was called',
  doc         VARIANT   COMMENT 'the stored document untouched: {fetched_at, endpoint, params, response, ...}',
  source_file STRING    COMMENT 'volume file the line came from',
  loaded_at   TIMESTAMP COMMENT 'when COPY INTO loaded it'
)
COMMENT 'Raw API-Football documents, append-only. Loaded by football_daily / bronze.'
CLUSTER BY (kind, fixture_id);

COPY INTO football.bronze.api_football_raw
FROM (
  SELECT
    v:kind::string            AS kind,
    v:s3_key::string          AS s3_key,
    v:league::int             AS league,
    v:season::int             AS season,
    v:fixture_id::bigint      AS fixture_id,
    v:fetched_at::timestamp   AS fetched_at,
    v:doc                     AS doc,
    _metadata.file_path       AS source_file,
    current_timestamp()       AS loaded_at
  FROM '/Volumes/football/bronze/raw/'
)
FILEFORMAT = JSON
PATTERN = '*/sync=*/part-*.json.gz'
FORMAT_OPTIONS ('singleVariantColumn' = 'v');
