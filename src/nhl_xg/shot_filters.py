"""Filters for excluding pulled-goalie attempts from NHL play-by-play."""

from __future__ import annotations

from typing import Any


SHOT_EVENT_TYPES = {"goal", "shot-on-goal", "missed-shot"}
PENALTY_SHOT_EVENT_TYPES = SHOT_EVENT_TYPES | {"failed-shot-attempt"}


def decode_situation_code(
    situation: Any,
) -> tuple[int, int, int, int] | None:
    if not isinstance(situation, str) or len(situation) != 4 or not situation.isdigit():
        return None
    away_goalie, away_skaters, home_skaters, home_goalie = map(int, situation)
    return away_goalie, away_skaters, home_skaters, home_goalie


def defending_goalie_status(game: dict[str, Any], play: dict[str, Any]) -> int | None:
    decoded = decode_situation_code(play.get("situationCode"))
    details = play.get("details") or {}
    shooter_team_id = details.get("eventOwnerTeamId")
    if decoded is None:
        return None

    if shooter_team_id == (game.get("awayTeam") or {}).get("id"):
        return decoded[3]
    if shooter_team_id == (game.get("homeTeam") or {}).get("id"):
        return decoded[0]
    return None


def is_empty_net_shot(game: dict[str, Any], play: dict[str, Any]) -> bool:
    return (
        play.get("typeDescKey") in SHOT_EVENT_TYPES
        and defending_goalie_status(game, play) == 0
    )


def is_penalty_shot(
    play: dict[str, Any],
    previous_play: dict[str, Any] | None,
) -> bool:
    if play.get("typeDescKey") not in PENALTY_SHOT_EVENT_TYPES or previous_play is None:
        return False

    previous_details = previous_play.get("details") or {}
    if (
        previous_play.get("typeDescKey") != "penalty"
        or previous_details.get("typeCode") != "PS"
    ):
        return False

    situation = decode_situation_code(play.get("situationCode"))
    return situation is not None and (situation[1] == 0 or situation[2] == 0)


def filter_excluded_shots(game: dict[str, Any]) -> int:
    plays = game.get("plays")
    if not isinstance(plays, list):
        raise ValueError(f"Game {game.get('id')} has no plays array")

    retained = []
    removed = 0
    previous_play = None
    for play in plays:
        if is_empty_net_shot(game, play) or is_penalty_shot(play, previous_play):
            removed += 1
        else:
            retained.append(play)
        previous_play = play
    game["plays"] = retained
    return removed
