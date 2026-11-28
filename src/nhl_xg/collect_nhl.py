"""Download NHL regular-season play-by-play JSON by season."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import date
import json
import os
from pathlib import Path
import tempfile
import threading
import time

import requests

from nhl_xg.shot_filters import filter_excluded_shots


API_ROOT = "https://api-web.nhle.com/v1"
MAX_WORKERS = 4
REQUEST_INTERVAL_SECONDS = 0.25
_request_lock = threading.Lock()
_last_request_time = 0.0


def _get_json(url: str) -> dict:
    global _last_request_time

    for attempt in range(5):
        with _request_lock:
            wait = REQUEST_INTERVAL_SECONDS - (time.monotonic() - _last_request_time)
            if wait > 0:
                time.sleep(wait)
            _last_request_time = time.monotonic()

        try:
            response = requests.get(
                url,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "nhl-xg-fairness data collection",
                },
                timeout=45,
            )
            response.raise_for_status()
            return response.json()
        except requests.HTTPError as error:
            if error.response.status_code not in (429, 500, 502, 503, 504) or attempt == 4:
                raise
            retry_after = error.response.headers.get("Retry-After")
            try:
                delay = float(retry_after) if retry_after else 2**attempt
            except ValueError:
                delay = 2**attempt
        except requests.RequestException:
            if attempt == 4:
                raise
            delay = 2**attempt
        time.sleep(delay)

    raise RuntimeError(f"Could not retrieve JSON from {url}")


def _season_start_year(season: int) -> int:
    season_text = str(season)
    if len(season_text) != 8 or int(season_text[4:]) != int(season_text[:4]) + 1:
        raise ValueError(f"Expected season in YYYYyyyy format, got {season}")
    return int(season_text[:4])


def game_ids_for_season(season: int) -> list[int]:
    start_year = _season_start_year(season)
    probe_date = date(start_year, 10, 1)
    probe = _get_json(f"{API_ROOT}/schedule/{probe_date.isoformat()}")
    start = date.fromisoformat(probe["regularSeasonStartDate"])
    end = date.fromisoformat(probe["regularSeasonEndDate"])
    if int(start.year) != start_year or int(probe.get("numberOfGames", 0)) == 0:
        raise ValueError(f"The NHL schedule did not return regular-season dates for {season}")

    game_ids = set()
    cursor = start
    while cursor <= end:
        schedule = _get_json(f"{API_ROOT}/schedule/{cursor.isoformat()}")
        for day in schedule.get("gameWeek", []):
            for game in day.get("games", []):
                if game.get("season") == season and game.get("gameType") == 2:
                    game_ids.add(game["id"])

        next_start = schedule.get("nextStartDate")
        if not next_start:
            if cursor <= end:
                raise RuntimeError(f"Schedule ended before regular season {season} was complete")
            break
        next_cursor = date.fromisoformat(next_start)
        if next_cursor <= cursor:
            raise RuntimeError(f"Schedule pagination stalled at {cursor} for season {season}")
        cursor = next_cursor

    if not game_ids:
        raise RuntimeError(f"No regular-season game IDs found for {season}")
    return sorted(game_ids)


def _fetch_game(game_id: int, season: int) -> dict:
    game = _get_json(f"{API_ROOT}/gamecenter/{game_id}/play-by-play")
    if game.get("id") != game_id or game.get("season") != season:
        raise ValueError(f"Unexpected game response for game {game_id}")
    if game.get("gameType") != 2:
        raise ValueError(f"Game {game_id} is not a regular-season game")
    if not isinstance(game.get("plays"), list):
        raise ValueError(f"Game {game_id} response has no plays array")
    filter_excluded_shots(game)
    return game


def download_season(season: int, output_dir: Path, overwrite: bool = False) -> Path:
    output_path = output_dir / f"{season}.json"
    if output_path.exists() and not overwrite:
        raise FileExistsError(f"{output_path} already exists; pass --overwrite to replace it")

    game_ids = game_ids_for_season(season)
    print(f"{season}: found {len(game_ids)} regular-season games")
    output_dir.mkdir(parents=True, exist_ok=True)

    handle = tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=output_dir,
        prefix=f".{season}.",
        suffix=".tmp",
        delete=False,
    )
    temp_path = Path(handle.name)
    try:
        with handle, ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            handle.write("[\n")
            for batch_start in range(0, len(game_ids), MAX_WORKERS * 4):
                batch = game_ids[batch_start : batch_start + MAX_WORKERS * 4]
                futures = [executor.submit(_fetch_game, game_id, season) for game_id in batch]
                for offset, future in enumerate(futures):
                    game = future.result()
                    if batch_start + offset:
                        handle.write(",\n")
                    serialized = json.dumps(game, ensure_ascii=False, indent=2)
                    handle.write("  " + serialized.replace("\n", "\n  "))
                    completed = batch_start + offset + 1
                    if completed % 100 == 0 or completed == len(game_ids):
                        print(f"{season}: downloaded {completed}/{len(game_ids)} games")
            handle.write("\n]\n")
            handle.flush()
            os.fsync(handle.fileno())

        os.replace(temp_path, output_path)
    except Exception:
        temp_path.unlink(missing_ok=True)
        raise

    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--seasons",
        nargs="+",
        type=int,
        required=True,
        help="Season identifiers in YYYYyyyy format, such as 20232024",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/raw/nhl"),
        help="Directory for season JSON files (default: data/raw/nhl)",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace season files that already exist",
    )
    args = parser.parse_args()

    for season in args.seasons:
        download_season(season, args.output_dir, overwrite=args.overwrite)


if __name__ == "__main__":
    main()
