CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS clean;

CREATE OR REPLACE TABLE raw.nhl_games AS
SELECT *
FROM read_json_auto(
    'data/raw/nhl/*.json',
    format = 'array',
    union_by_name = true
);

CREATE OR REPLACE TABLE raw.moneypuck_shots AS
SELECT *
FROM read_csv_auto(
    'data/raw/moneypuck/shots_*.csv',
    header = true,
    union_by_name = true
);
