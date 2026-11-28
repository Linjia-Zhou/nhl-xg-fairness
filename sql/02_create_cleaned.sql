CREATE OR REPLACE TABLE clean.nhl_shots AS
WITH ordered_plays AS (
    SELECT
        g.id AS game_id,
        play.eventId AS event_id,
        play.sortOrder AS sort_order,
        play.typeDescKey AS event_type,
        play.situationCode AS situation_code,
        lag(play.typeDescKey) OVER (
            PARTITION BY g.id ORDER BY play.sortOrder
        ) AS previous_event_type,
        lag(play.details.typeCode) OVER (
            PARTITION BY g.id ORDER BY play.sortOrder
        ) AS previous_type_code
    FROM raw.nhl_games AS g
    CROSS JOIN UNNEST(g.plays) AS event(play)
    WHERE g.gameType = 2
),
penalty_shot_events AS (
    SELECT game_id, sort_order
    FROM ordered_plays
    WHERE previous_event_type = 'penalty'
      AND previous_type_code = 'PS'
      AND event_type IN ('goal', 'shot-on-goal', 'missed-shot', 'failed-shot-attempt')
      AND (
          try_cast(substr(situation_code, 2, 1) AS INTEGER) = 0
          OR try_cast(substr(situation_code, 3, 1) AS INTEGER) = 0
      )
),
shot_events AS (
    SELECT
        g.id AS game_id,
        g.season,
        g.gameDate AS game_date,
        g.gameType AS game_type,
        g.venue."default" AS arena,
        g.homeTeam.abbrev AS home_team,
        g.awayTeam.abbrev AS away_team,
        play.homeTeamDefendingSide AS home_team_defending_side,
        play.eventId AS event_id,
        play.sortOrder AS sort_order,
        play.periodDescriptor.number AS period,
        play.periodDescriptor.periodType AS period_type,
        play.timeInPeriod AS time_in_period,
        play.timeRemaining AS time_remaining,
        play.situationCode AS situation_code,
        try_cast(substr(play.situationCode, 1, 1) AS INTEGER) AS away_goalie_on_ice,
        try_cast(substr(play.situationCode, 2, 1) AS INTEGER) AS away_skaters_on_ice,
        try_cast(substr(play.situationCode, 3, 1) AS INTEGER) AS home_skaters_on_ice,
        try_cast(substr(play.situationCode, 4, 1) AS INTEGER) AS home_goalie_on_ice,
        play.typeDescKey AS event_type,
        play.details.eventOwnerTeamId AS event_owner_team_id,
        play.details.shootingPlayerId AS shooter_id,
        play.details.goalieInNetId AS goalie_id,
        play.details.shotType AS shot_type,
        play.details.xCoord AS x_coord,
        play.details.yCoord AS y_coord,
        play.details.zoneCode AS zone_code,
        CASE
            WHEN play.details.eventOwnerTeamId = g.homeTeam.id
              AND play.homeTeamDefendingSide = 'left' THEN 1
            WHEN play.details.eventOwnerTeamId = g.homeTeam.id
              AND play.homeTeamDefendingSide = 'right' THEN -1
            WHEN play.details.eventOwnerTeamId = g.awayTeam.id
              AND play.homeTeamDefendingSide = 'left' THEN -1
            WHEN play.details.eventOwnerTeamId = g.awayTeam.id
              AND play.homeTeamDefendingSide = 'right' THEN 1
        END AS attacking_right_multiplier,
        play.typeDescKey = 'goal' AS is_goal,
        play.details.goalieInNetId IS NULL AS goalie_id_missing,
        play.details.xCoord IS NULL OR play.details.yCoord IS NULL AS coordinates_missing
    FROM raw.nhl_games AS g
    CROSS JOIN UNNEST(g.plays) AS event(play)
    WHERE g.gameType = 2
      AND play.typeDescKey IN ('goal', 'shot-on-goal', 'missed-shot')
      AND play.periodDescriptor.periodType IS DISTINCT FROM 'SO'
      AND CASE
            WHEN play.details.eventOwnerTeamId = g.awayTeam.id
              THEN substr(play.situationCode, 4, 1)
            WHEN play.details.eventOwnerTeamId = g.homeTeam.id
              THEN substr(play.situationCode, 1, 1)
          END = '1'
      AND NOT EXISTS (
          SELECT 1
          FROM penalty_shot_events AS penalty_shot
          WHERE penalty_shot.game_id = g.id
            AND penalty_shot.sort_order = play.sortOrder
      )
)
SELECT
    *,
    CASE
        WHEN attacking_right_multiplier = 1 THEN 'right'
        WHEN attacking_right_multiplier = -1 THEN 'left'
    END AS attacking_direction,
    x_coord * attacking_right_multiplier AS x_coord_attacking_right,
    y_coord * attacking_right_multiplier AS y_coord_attacking_right
FROM shot_events;

CREATE OR REPLACE TABLE clean.moneypuck_shots AS
SELECT
    *,
    CAST(goal AS BOOLEAN) AS is_goal,
    xGoal AS moneypuck_xg,
    xCordAdjusted AS x_coord_attacking_right,
    yCordAdjusted AS y_coord_attacking_right
FROM raw.moneypuck_shots
WHERE isPlayoffGame = 0
  AND event IN ('GOAL', 'SHOT', 'MISS')
  AND period <> 5
  AND shotOnEmptyNet = 0;
