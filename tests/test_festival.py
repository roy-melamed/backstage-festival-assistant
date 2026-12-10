"""Verify the fictional source records and expected answers, independently of any LLM."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import unittest
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
FESTIVAL = json.loads((ROOT / "data/sidewave.json").read_text())
RECORDS = {row["id"]: row for row in FESTIVAL["records"]}
CASES = [json.loads(line) for line in (ROOT / "evals/demo.jsonl").read_text().splitlines()]
SNAPSHOT = datetime.fromisoformat(FESTIVAL["as_of"])


def current_at(when):
    known = {key: row for key, row in RECORDS.items()
             if datetime.fromisoformat(row["published_at"]) <= when}
    retired = {row.get("supersedes") for row in known.values()}
    return {key: row for key, row in known.items() if key not in retired}


def clock(value):
    return datetime.fromisoformat(FESTIVAL["day"] + "T" + value).replace(
        tzinfo=ZoneInfo(FESTIVAL["timezone"]))


class FestivalFixtures(unittest.TestCase):
    def test_identifiers_and_replacements(self):
        self.assertEqual(len(RECORDS), len(FESTIVAL["records"]))
        self.assertEqual(len(CASES), len({case["id"] for case in CASES}))
        self.assertEqual({case["id"] for case in CASES}, {
            "boundary", "too-late", "bags", "old-venue", "conflict", "ambiguous", "missing", "updated"
        })
        self.assertEqual(clock("17:00"), SNAPSHOT)
        for row in RECORDS.values():
            if "supersedes" in row:
                previous = RECORDS[row["supersedes"]]
                self.assertEqual(row["act_id"], previous["act_id"])
                self.assertGreater(datetime.fromisoformat(row["published_at"]),
                                   datetime.fromisoformat(previous["published_at"]))

    def test_schedule_change(self):
        self.assertIn("S02", current_at(clock("16:09")))
        self.assertNotIn("U03", current_at(clock("16:09")))
        self.assertNotIn("S02", current_at(clock("16:10")))
        now = current_at(SNAPSHOT)
        case = next(c for c in CASES if c["id"] == "updated")
        self.assertEqual((now["U03"]["venue"], now["U03"]["start"]),
                         (case["venue"], case["start"]))

    def test_evidence_and_clarification(self):
        now = current_at(SNAPSHOT)
        for case in CASES:
            with self.subTest(case=case["id"]):
                self.assertEqual(bool(case["sources"]), case["action"] != "unknown")
                self.assertTrue(set(case["sources"]).issubset(now))
                if case["action"] == "clarify":
                    artists = {now[s]["artist"] for s in case["sources"]}
                    self.assertGreater(len(artists), 1)
                    self.assertEqual(artists, set(case["options"]))

    def test_route_and_entry(self):
        now = current_at(SNAPSHOT)
        act, venue, walk, gate = (now[key] for key in ("S01","U03","W05","V04"))
        self.assertEqual(walk["origin"], act["venue"])
        self.assertEqual(walk["venue"], venue["venue"])
        self.assertEqual(gate["venue"], venue["venue"])
        travel = timedelta(minutes=walk["minutes"])
        deadline = clock(gate["last_entry"])
        arrival = clock(act["end"]) + travel
        for case in CASES:
            if case["id"] == "conflict":
                self.assertEqual(set(case["sources"]), {"S01","U03","W05","V04"})
                self.assertEqual(arrival, clock(case["arrival"]))
                self.assertEqual(deadline - travel, clock(case["latest_departure"]))
                self.assertEqual(arrival - deadline, timedelta(minutes=case["late_minutes"]))
            if "allowed" in case:
                self.assertEqual(case["sources"], [gate["id"]])
                self.assertIn(case["arrival"], case["turns"][0])
                self.assertEqual(case["arrival"], {"boundary":"20:45","too-late":"20:46"}[case["id"]])
                self.assertEqual(clock(case["arrival"]) <= deadline, case["allowed"])

    def test_bag_rules_are_venue_specific(self):
        now = current_at(SNAPSHOT)
        for case in CASES:
            if "backpacks" not in case:
                continue
            rules = [now[s] for s in case["sources"] if now[s]["kind"] == "bags"]
            self.assertEqual(len(rules), 1)
            self.assertEqual(rules[0]["venue"], case["venue"])
            self.assertEqual(rules[0]["backpacks"], case["backpacks"])
            if "litres" in case:
                self.assertLessEqual(case["litres"], rules[0]["max_backpack_litres"])
                self.assertIn(str(case["litres"]) + "-litre", case["turns"][0])
            if case["id"] == "bags":
                self.assertEqual(case["venue"], now["U03"]["venue"])

    def test_tomorrow_has_no_listing(self):
        case = next(c for c in CASES if c["id"] == "missing")
        self.assertIn("tomorrow", case["turns"][0].lower())
        self.assertEqual(case["action"], "unknown")
        tomorrow = (SNAPSHOT.date() + timedelta(days=1)).isoformat()
        days = {r.get("day", FESTIVAL["day"]) for r in RECORDS.values()
                if r.get("artist") == "Neon Orchard"}
        self.assertNotIn(tomorrow, days)
