"""Offline tests for the standalone fixture reconciler."""

import copy
import unittest

from v4_reconcile import reconcile


def fixture():
    record = {
        "match_id": "83726",
        "league": "2. Bundesliga",
        "home": "VfL Wolfsburg",
        "away": "1. FC Magdeburg",
        "kickoff_utc": "2026-12-06T12:30:00+00:00",
    }
    source = {
        "matchID": 83726,
        "team1": {"teamName": "VfL Wolfsburg"},
        "team2": {"teamName": "1. FC Magdeburg"},
        "matchDateTimeUTC": "2026-12-06T12:30:00Z",
        "matchIsFinished": True,
        "matchResults": [
            {"resultTypeKind": "After90Minutes", "pointsTeam1": 0, "pointsTeam2": 0}
        ],
    }
    return record, source


class ReconcileTests(unittest.TestCase):
    def test_valid_zero_score(self):
        record, source = fixture()
        self.assertEqual(reconcile(record, source), {"status": "resolved", "home_score": 0, "away_score": 0})

    def test_missing_source(self):
        record, _ = fixture()
        self.assertEqual(reconcile(record, None), {"status": "missing"})

    def test_id_mismatch(self):
        record, source = fixture()
        source["matchID"] = 83727
        self.assertEqual(reconcile(record, source), {"status": "conflict"})

    def test_team_mismatch(self):
        record, source = fixture()
        source["team2"]["teamName"] = "Other Team"
        self.assertEqual(reconcile(record, source), {"status": "conflict"})

    def test_reschedule(self):
        record, source = fixture()
        source["matchDateTimeUTC"] = "2026-12-07T12:30:00Z"
        self.assertEqual(reconcile(record, source), {"status": "rescheduled"})

    def test_unfinished_is_pending_without_scores(self):
        record, source = fixture()
        source["matchIsFinished"] = False
        self.assertEqual(reconcile(record, source), {"status": "pending"})

    def test_duplicate_final_is_conflict(self):
        record, source = fixture()
        source["matchResults"].append(copy.deepcopy(source["matchResults"][0]))
        self.assertEqual(reconcile(record, source), {"status": "conflict"})

    def test_finished_without_final_is_conflict(self):
        record, source = fixture()
        source["matchResults"] = [{"resultTypeKind": "HalfTime", "pointsTeam1": 0, "pointsTeam2": 0}]
        self.assertEqual(reconcile(record, source), {"status": "conflict"})

    def test_malformed_result_is_conflict(self):
        record, source = fixture()
        source["matchResults"][0]["pointsTeam1"] = "0"
        self.assertEqual(reconcile(record, source), {"status": "conflict"})

    def test_negative_and_boolean_scores_are_conflicts(self):
        record, source = fixture()
        for invalid in (-1, True):
            with self.subTest(invalid=invalid):
                source["matchResults"][0]["pointsTeam2"] = invalid
                self.assertEqual(reconcile(record, source), {"status": "conflict"})

    def test_malformed_utc_is_conflict(self):
        record, source = fixture()
        source["matchDateTimeUTC"] = "2026-12-06T12:30:00"
        self.assertEqual(reconcile(record, source), {"status": "conflict"})

    def test_malformed_source_is_conflict(self):
        record, _ = fixture()
        self.assertEqual(reconcile(record, {"matchID": 83726}), {"status": "conflict"})

    def test_inputs_are_not_mutated(self):
        record, source = fixture()
        original = copy.deepcopy((record, source))
        reconcile(record, source)
        self.assertEqual((record, source), original)


if __name__ == "__main__":
    unittest.main()
