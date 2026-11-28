import json
import tempfile
import unittest
from pathlib import Path

from nhl_xg.load_data import filter_nhl_json_file
from nhl_xg.shot_filters import decode_situation_code, filter_excluded_shots


class SituationCodeTests(unittest.TestCase):
    def test_decodes_goalie_and_skater_digits_in_order(self):
        self.assertEqual(decode_situation_code("1551"), (1, 5, 5, 1))
        self.assertEqual(decode_situation_code("1451"), (1, 4, 5, 1))
        self.assertEqual(decode_situation_code("0651"), (0, 6, 5, 1))

    def test_returns_none_for_missing_or_malformed_code(self):
        self.assertIsNone(decode_situation_code(None))
        self.assertIsNone(decode_situation_code("15x1"))


class EmptyNetShotFilterTests(unittest.TestCase):
    def setUp(self):
        self.game = {
            "id": 1,
            "homeTeam": {"id": 2},
            "awayTeam": {"id": 1},
            "plays": [
                {
                    "typeDescKey": "goal",
                    "situationCode": "0651",
                    "details": {"eventOwnerTeamId": 2},
                },
                {
                    "typeDescKey": "missed-shot",
                    "situationCode": "1560",
                    "details": {"eventOwnerTeamId": 1},
                },
                {
                    "typeDescKey": "shot-on-goal",
                    "situationCode": "1551",
                    "details": {"eventOwnerTeamId": 1, "goalieInNetId": None},
                },
                {
                    "typeDescKey": "missed-shot",
                    "situationCode": "1551",
                    "details": {"eventOwnerTeamId": 1},
                },
                {
                    "typeDescKey": "faceoff",
                    "situationCode": "0651",
                    "details": {"eventOwnerTeamId": 2},
                },
            ],
        }

    def test_removes_empty_net_shots_but_keeps_other_events(self):
        removed = filter_excluded_shots(self.game)

        self.assertEqual(removed, 2)
        self.assertEqual(
            [play["typeDescKey"] for play in self.game["plays"]],
            ["shot-on-goal", "missed-shot", "faceoff"],
        )

    def test_streaming_json_filter_is_idempotent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "season.json"
            game = {
                **self.game,
                "plays": [
                    *self.game["plays"],
                    {"typeDescKey": "penalty", "details": {"typeCode": "PS"}},
                    {
                        "typeDescKey": "goal",
                        "situationCode": "0101",
                        "details": {"eventOwnerTeamId": 1},
                    },
                ],
            }
            path.write_text(json.dumps([game]), encoding="utf-8")

            self.assertEqual(filter_nhl_json_file(path), 3)
            games = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(len(games[0]["plays"]), 4)
            self.assertEqual(filter_nhl_json_file(path), 0)


class PenaltyShotFilterTests(unittest.TestCase):
    def test_removes_only_attempts_immediately_after_ps_penalties(self):
        ps_penalty = {
            "typeDescKey": "penalty",
            "details": {"typeCode": "PS"},
        }
        game = {
            "id": 2,
            "homeTeam": {"id": 2},
            "awayTeam": {"id": 1},
            "plays": [
                ps_penalty,
                {
                    "typeDescKey": "goal",
                    "situationCode": "0101",
                    "details": {"eventOwnerTeamId": 1},
                },
                ps_penalty,
                {
                    "typeDescKey": "missed-shot",
                    "situationCode": "1010",
                    "details": {"eventOwnerTeamId": 2},
                },
                ps_penalty,
                {
                    "typeDescKey": "stoppage",
                    "situationCode": "0101",
                    "details": {},
                },
                {
                    "typeDescKey": "penalty",
                    "details": {"typeCode": "OTHER"},
                },
                {
                    "typeDescKey": "shot-on-goal",
                    "situationCode": "0101",
                    "details": {"eventOwnerTeamId": 1},
                },
                ps_penalty,
                {
                    "typeDescKey": "failed-shot-attempt",
                    "situationCode": "0101",
                    "details": {"eventOwnerTeamId": 1},
                },
            ],
        }

        removed = filter_excluded_shots(game)

        self.assertEqual(removed, 3)
        self.assertEqual(
            [play["typeDescKey"] for play in game["plays"]],
            [
                "penalty",
                "penalty",
                "penalty",
                "stoppage",
                "penalty",
                "shot-on-goal",
                "penalty",
            ],
        )


if __name__ == "__main__":
    unittest.main()
