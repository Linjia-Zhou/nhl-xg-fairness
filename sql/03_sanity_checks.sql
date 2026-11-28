-- Season totals and shooting percentage. Goals are included in shots on goal.
WITH nhl AS (
    SELECT
        season,
        count(*) AS attempts,
        count(*) FILTER (WHERE is_goal) AS goals,
        count(*) FILTER (WHERE event_type = 'shot-on-goal') AS saved_shots_on_goal,
        count(DISTINCT game_id) AS games
    FROM clean.nhl_shots
    GROUP BY season
),
moneypuck AS (
    SELECT
        season + 1 AS season,
        count(*) AS attempts,
        count(*) FILTER (WHERE event = 'GOAL') AS goals,
        count(*) FILTER (WHERE event = 'SHOT') AS saved_shots_on_goal,
        count(DISTINCT game_id) AS games
    FROM clean.moneypuck_shots
    GROUP BY season
)
SELECT
    nhl.season,
    nhl.games AS nhl_games,
    nhl.attempts AS nhl_attempts,
    nhl.goals AS nhl_goals,
    round(100.0 * nhl.goals / nullif(nhl.goals + nhl.saved_shots_on_goal, 0), 3)
        AS nhl_shooting_pct,
    round(1.0 * nhl.attempts / nhl.games, 2) AS nhl_attempts_per_game,
    moneypuck.games AS moneypuck_games,
    moneypuck.attempts AS moneypuck_attempts,
    moneypuck.goals AS moneypuck_goals,
    round(
        100.0 * moneypuck.goals
        / nullif(moneypuck.goals + moneypuck.saved_shots_on_goal, 0),
        3
    ) AS moneypuck_shooting_pct,
    round(1.0 * moneypuck.attempts / moneypuck.games, 2)
        AS moneypuck_attempts_per_game,
    nhl.attempts - moneypuck.attempts AS attempt_difference,
    nhl.goals - moneypuck.goals AS goal_difference
FROM nhl
JOIN moneypuck ON moneypuck.season = nhl.season % 10000
ORDER BY nhl.season;

-- Per-game attempt distribution. The two providers' game identifiers differ,
-- so compare distributions rather than attempting a game-ID join.
WITH per_game AS (
    SELECT 'NHL' AS source, season, game_id, count(*) AS attempts
    FROM clean.nhl_shots
    GROUP BY season, game_id
    UNION ALL
    SELECT 'MoneyPuck', season * 10000 + season + 1, game_id, count(*)
    FROM clean.moneypuck_shots
    GROUP BY season, game_id
)
SELECT
    source,
    season,
    count(*) AS games,
    round(avg(attempts), 2) AS mean_attempts,
    quantile_cont(attempts, 0.5) AS median_attempts,
    min(attempts) AS min_attempts,
    quantile_cont(attempts, 0.95) AS p95_attempts,
    max(attempts) AS max_attempts
FROM per_game
GROUP BY source, season
ORDER BY season, source;

-- Distance distribution by zone. NHL distances use attacking-right coordinates
-- and the goal at (89, 0), while MoneyPuck supplies shotDistance.
WITH distances AS (
    SELECT
        'NHL' AS source,
        season,
        zone_code AS shot_zone,
        sqrt(
            pow(89 - x_coord_attacking_right, 2)
            + pow(y_coord_attacking_right, 2)
        ) AS distance
    FROM clean.nhl_shots
    UNION ALL
    SELECT
        'MoneyPuck',
        season * 10000 + season + 1,
        CASE
            WHEN (team = 'HOME' AND location = 'AWAYZONE')
              OR (team = 'AWAY' AND location = 'HOMEZONE') THEN 'O'
            WHEN (team = 'HOME' AND location = 'HOMEZONE')
              OR (team = 'AWAY' AND location = 'AWAYZONE') THEN 'D'
            WHEN location = 'Neu. Zone' THEN 'N'
        END,
        shotDistance
    FROM clean.moneypuck_shots
)
SELECT
    source,
    season,
    shot_zone,
    count(*) AS shots,
    round(avg(distance), 2) AS mean_distance,
    round(quantile_cont(distance, 0.25), 2) AS p25_distance,
    round(quantile_cont(distance, 0.5), 2) AS median_distance,
    round(quantile_cont(distance, 0.75), 2) AS p75_distance,
    round(max(distance), 2) AS max_distance
FROM distances
GROUP BY source, season, shot_zone
ORDER BY season, shot_zone, source;

-- Confirm all retained NHL shot events have four decoded situation digits.
SELECT
    season,
    count(*) AS shots,
    count(*) FILTER (
        WHERE away_goalie_on_ice IS NULL
           OR away_skaters_on_ice IS NULL
           OR home_skaters_on_ice IS NULL
           OR home_goalie_on_ice IS NULL
    ) AS undecoded_situation_codes
FROM clean.nhl_shots
GROUP BY season
ORDER BY season;
