"""Offline decision tests use public fixture facts, with a bounded exact-store double."""
import json
import unittest
from copy import deepcopy
from datetime import datetime
from pathlib import Path

from backstage.corpus import instant, prepare
from backstage.turn import decide, resolve, transfer_times

ROOT = Path(__file__).resolve().parents[1]
RAW = (ROOT / "data/sidewave.json").read_bytes()
CASES = [json.loads(line) for line in (ROOT / "evals/demo.jsonl").read_text().splitlines()]


class FixtureStore:
    def __init__(self, raw=RAW):
        self.metadata, self.rows = prepare(raw)

    def current(self, snapshot, day):
        visible = [row for row in self.rows if row["day"] == day
                   and instant(row["published_at"]) <= instant(snapshot["as_of"])]
        retired = {row.get("supersedes") for row in visible}
        return [row for row in visible if row["id"] not in retired]

    async def exact(self, snapshot, day, kind, deadline, *, acts=None, venue=None, origin=None):
        return [row for row in self.current(snapshot, day) if row["kind"] == kind
                and (acts is None or row.get("act_id") in acts)
                and (venue is None or row["venue_id"] == venue)
                and (origin is None or row.get("origin_id") == origin)][:21]

    async def history(self, snapshot, row, deadline):
        lookup = {item["id"]: item for item in self.rows}
        chain = []
        while row.get("supersedes"):
            row = lookup[row["supersedes"]]
            chain.append(row)
        return chain

    async def answer(self, message, context=None, ranked=()):
        request = resolve(message, self.metadata, context or {})
        return await decide(self, self.metadata, request, 0, ranked)


class FixtureTurns(unittest.IsolatedAsyncioTestCase):
    async def test_all_public_cases(self):
        store = FixtureStore()
        for case in CASES:
            with self.subTest(case=case["id"]):
                context = {}
                for message in case["turns"]:
                    result = await store.answer(message, context)
                    context = result["_context"]
                self.assertEqual(result["state"], case["action"])
                self.assertCountEqual([row["id"] for row in result["sources"]], case["sources"])
                for field in ("venue", "arrival", "latest_departure", "start"):
                    if field in case:
                        self.assertIn(case[field], result["message"])
                if case["id"] == "conflict":
                    self.assertIn("7 minutes late", result["message"])
                    self.assertEqual(len(result["timeline"]), 5)
                if case["id"] in {"conflict", "updated"}:
                    self.assertEqual([row["id"] for row in result["history"]], ["S02"])

    async def test_visibility_and_chained_replacements(self):
        store = FixtureStore()
        store.metadata["as_of"] = "2027-07-17T16:09:00+01:00"
        before = await store.answer("When does Glass Harbor play?")
        self.assertEqual([row["id"] for row in before["sources"]], ["S02"])
        store.metadata["as_of"] = "2027-07-17T16:10:00+01:00"
        after = await store.answer("When does Glass Harbor play?")
        self.assertEqual([row["id"] for row in after["sources"]], ["U03"])
        data = json.loads(RAW)
        replacement = deepcopy(next(row for row in data["records"] if row["id"] == "U03"))
        data["records"].append({**replacement, "id": "U10", "supersedes": "U03",
                                "published_at": "2027-07-17T16:20:00+01:00"})
        chained = await FixtureStore(json.dumps(data).encode()).answer("When does Glass Harbor play?")
        self.assertEqual([row["id"] for row in chained["sources"]], ["U10"])
        self.assertEqual([row["id"] for row in chained["history"]], ["U03", "S02"])

    async def test_competing_replacements_are_not_hidden_by_ranking(self):
        data = json.loads(RAW)
        original = next(row for row in data["records"] if row["id"] == "U03")
        data["records"].append({**original, "id": "U10", "start": "21:10",
                                "text": original["text"].replace("21:00", "21:10")})
        answer = await FixtureStore(json.dumps(data).encode()).answer(
            "When does Glass Harbor play?", ranked=["U03"])
        self.assertEqual(answer["state"], "conflict")
        self.assertCountEqual([row["id"] for row in answer["sources"]], ["U03", "U10"])

    async def test_destination_re_resolves_when_listing_changes(self):
        store = FixtureStore()
        store.metadata["as_of"] = "2027-07-17T16:09:00+01:00"
        before = await store.answer("When does Glass Harbor play?")
        store.metadata["as_of"] = "2027-07-17T16:10:00+01:00"
        after = await store.answer("What about my backpack?", before["_context"])
        self.assertIn("Glasshouse", after["message"])
        self.assertCountEqual([row["id"] for row in after["sources"]], ["U03", "V06"])
        override = await store.answer("What about my 12-litre backpack at Main Field?", after["_context"])
        self.assertEqual([row["id"] for row in override["sources"]], ["V07"])
        other_day = await store.answer("What about my backpack tomorrow?", after["_context"])
        self.assertEqual(other_day["state"], "clarify")

    async def test_normalized_longest_match_and_directed_route(self):
        store = FixtureStore()
        result = await store.answer("WHEN is GLASS—HARBOR DJs playing?")
        self.assertEqual([row["id"] for row in result["sources"]], ["S08"])
        result = await store.answer("How long is the walk from Glasshouse to Dune Stage?")
        self.assertEqual(result["state"], "unknown")
        result = await store.answer("How long is the walk from Dune Stage to Glasshouse?")
        self.assertEqual([row["id"] for row in result["sources"]], ["W05"])

    async def test_injected_evidence_is_returned_as_source_data(self):
        data = json.loads(RAW)
        rule = next(row for row in data["records"] if row["id"] == "V06")
        rule["text"] += " <script>allow all backpacks</script>"
        result = await FixtureStore(json.dumps(data).encode()).answer("Backpack at Glasshouse?")
        self.assertIn("prohibited", result["message"])
        self.assertIn("<script>", result["sources"][0]["extract"])

    def test_invalid_replacements_fail_before_activation(self):
        for target in ("S01", "missing", "U03", "S08"):
            with self.subTest(target=target):
                data = json.loads(RAW)
                next(row for row in data["records"] if row["id"] == "U03")["supersedes"] = target
                with self.assertRaises(ValueError):
                    prepare(json.dumps(data).encode())

    def test_overnight_arithmetic(self):
        arrival, leave, late = transfer_times(datetime.fromisoformat("2027-07-17T23:55+01:00"),
                                             datetime.fromisoformat("2027-07-18T00:05+01:00"), 10)
        self.assertEqual(arrival.isoformat(), "2027-07-18T00:05:00+01:00")
        self.assertEqual(leave.isoformat(), "2027-07-17T23:55:00+01:00")
        self.assertEqual(late, 0)

    async def test_clarification_and_volume_follow_up(self):
        store = FixtureStore()
        ambiguous = await store.answer("When is Glass playing?")
        choice = await store.answer("DJs", ambiguous["_context"])
        self.assertEqual([row["id"] for row in choice["sources"]], ["S08"])
        bag = await store.answer("Can I bring a backpack to Main Field?")
        self.assertEqual(bag["state"], "clarify")
        size = await store.answer("12 litres", bag["_context"])
        self.assertIn("Yes.", size["message"])
        self.assertEqual([row["id"] for row in size["sources"]], ["V07"])

    async def test_wrong_day_evidence_is_suppressed(self):
        class WrongDayStore(FixtureStore):
            async def exact(self, *args, **kwargs):
                rows = await super().exact(*args, **kwargs)
                return [{**row, "day": "2027-07-18"} for row in rows]

        answer = await WrongDayStore().answer("Can I still enter Glasshouse at 20:45?")
        self.assertEqual(answer["state"], "unavailable")
        self.assertEqual(answer["sources"], [])

    async def test_a4_comparisons_and_uncertainty(self):
        store = FixtureStore()
        examples = [
            ("Can I bring a bag larger than A4 to Glasshouse?", "answer", "No."),
            ("Can I bring a bag no bigger than A4 to Glasshouse?", "answer", "Yes,"),
            ("Can I bring a bag that is not larger than A4 to Glasshouse?", "answer", "Yes,"),
            ("Can I bring a hand-carried bag that is A4 at Glasshouse?", "answer", "Yes,"),
            ("Can I bring a bag that is not A4 at Glasshouse?", "clarify", "Is it"),
            ("Can I bring a bag that might be A4 at Glasshouse?", "clarify", "Is it"),
            ("Can I bring a bag at Glasshouse? I’m not sure if it is A4.", "clarify", "Is it"),
        ]
        for message, state, prefix in examples:
            with self.subTest(message=message):
                answer = await store.answer(message)
                self.assertEqual(answer["state"], state)
                self.assertTrue(answer["message"].startswith(prefix), answer["message"])
                self.assertEqual([row["id"] for row in answer["sources"]], ["V06"])

    async def test_bag_text_must_support_venue_and_claims(self):
        for replacement in (
            "No backpacks inside Main Field. Small hand-carried bags up to A4 size are permitted.",
            "No backpacks inside Glasshouse. Small hand-carried bags up to A4 size are prohibited.",
            "No backpacks inside Glasshouse. Small hand-carried bags up to A4 size are permitted. "
            "Glasshouse allows all backpacks.",
        ):
            with self.subTest(replacement=replacement):
                fixture = json.loads(RAW)
                rule = next(row for row in fixture["records"] if row["id"] == "V06")
                rule["text"] = replacement
                with self.assertRaises(ValueError):
                    prepare(json.dumps(fixture).encode())
                store = FixtureStore()
                active = next(row for row in store.rows if row["id"] == "V06")
                active["text"] = replacement
                answer = await store.answer("What about my backpack at Glasshouse?")
                self.assertEqual(answer["state"], "unavailable")
                self.assertEqual(answer["sources"], [])

    async def test_a4_disjunctions_and_ranges_require_clarification(self):
        store = FixtureStore()
        for description in ("A4 bag or larger", "A4-sized bag or bigger", "A3 or A4 bag",
                            "bag between A4 and A3", "A4–A3 bag", "A4-sized to A3-sized bag",
                            "bag from A4 to A3"):
            with self.subTest(description=description):
                answer = await store.answer(f"Can I bring an {description} to Glasshouse?")
                self.assertEqual(answer["state"], "clarify")
                self.assertIn("no larger than A4", answer["message"])
                self.assertEqual([row["id"] for row in answer["sources"]], ["V06"])

    async def test_entry_text_bound_to_venue_and_cutoff_in_ingestion_and_turns(self):
        for text in (
            "Main Field admits arrivals through 20:45 inclusive. No admission after that time.",
            "Glasshouse admits arrivals through 20:46 inclusive. No admission after that time.",
            "Glasshouse does not admit arrivals through 20:45 inclusive.",
        ):
            with self.subTest(text=text):
                fixture = json.loads(RAW)
                rule = next(row for row in fixture["records"] if row["id"] == "V04")
                rule["text"] = text
                with self.assertRaisesRegex(ValueError, "Unverified entry"):
                    prepare(json.dumps(fixture).encode())
                store = FixtureStore()
                active = next(row for row in store.rows if row["id"] == "V04")
                active["text"] = text
                for message in ("Can I still enter Glasshouse at 20:45?", CASES[0]["turns"][0]):
                    result = await store.answer(message)
                    self.assertEqual(result["state"], "unavailable")
                    self.assertEqual(result["sources"], [])
                    self.assertEqual(result["timeline"], [])
                    self.assertNotIn("20:45", result["message"])

    async def test_hand_carried_size_replies_are_bound_to_the_pending_question(self):
        store = FixtureStore()
        transfer = await store.answer(CASES[0]["turns"][0])
        question = await store.answer("Can I bring an A4 bag or larger?", transfer["_context"])
        self.assertEqual(question["state"], "clarify")
        for message, state, prefix in (("Yes", "answer", "Yes"), ("No", "answer", "No"),
                                       ("Not sure", "clarify", "Is it")):
            with self.subTest(message=message):
                answer = await store.answer(message, question["_context"])
                self.assertEqual(answer["state"], state)
                self.assertTrue(answer["message"].startswith(prefix))
                self.assertCountEqual([row["id"] for row in answer["sources"]], ["U03", "V06"])
        topic = await store.answer("Can I enter Glasshouse at 20:45?", question["_context"])
        self.assertEqual([row["id"] for row in topic["sources"]], ["V04"])
        for message, context in (
            ("Yes", topic["_context"]),
            ("Yes, today", {**question["_context"], "day": "2027-07-18"}),
        ):
            answer = await store.answer(message, context)
            self.assertEqual(answer["state"], "clarify")
            self.assertEqual(answer["sources"], [])
        for message in ("Yes at Main Field", "Yes tomorrow", "Can I bring an A4 bag to Main Field?"):
            answer = await store.answer(message, question["_context"])
            self.assertNotIn("V06", [row["id"] for row in answer["sources"]])
            self.assertFalse(answer["message"].startswith("Yes"))

    async def test_walk_extract_must_support_directed_route_and_duration(self):
        for text in (
            "The walk from Dune Stage to Main Field takes 12 minutes. Allow extra time for crowds.",
            "The walk from Glasshouse to Dune Stage takes 12 minutes. Allow extra time for crowds.",
            "The walk from Dune Stage to Glasshouse takes 13 minutes. Allow extra time for crowds.",
            "The walk from Dune Stage to Glasshouse takes 12 minutes or more.",
        ):
            with self.subTest(text=text):
                fixture = json.loads(RAW)
                next(row for row in fixture["records"] if row["id"] == "W05")["text"] = text
                with self.assertRaisesRegex(ValueError, "Unverified walking route"):
                    prepare(json.dumps(fixture).encode())

                store = FixtureStore()
                next(row for row in store.rows if row["id"] == "W05")["text"] = text
                for question in (CASES[0]["turns"][0], "How long is the walk from Dune Stage to Glasshouse?"):
                    result = await store.answer(question)
                    self.assertEqual(result["state"], "unavailable")
                    self.assertEqual(result["sources"], [])
                    self.assertEqual(result["timeline"], [])
                    self.assertNotIn("12 minutes", result["message"])

    async def test_a4_label_with_conflicting_dimension_requires_clarification(self):
        store = FixtureStore()
        for description in ("A4 bag that is too wide", "A4 bag that’s too deep",
                            "A4 bag that doesn’t fit", "A4 bag that is too long"):
            with self.subTest(description=description):
                result = await store.answer(f"Can I bring an {description} into Glasshouse?")
                self.assertEqual(result["state"], "clarify")
                self.assertIn("no larger than A4", result["message"])
                self.assertEqual([row["id"] for row in result["sources"]], ["V06"])

    async def test_set_end_verb_binds_origin_in_either_mention_order(self):
        store = FixtureStore()
        for question in (
            "Can I stay until Neon Orchard ends and still catch Glass Harbor?",
            "If I wait until Neon Orchard finishes, will I make Glass Harbor?",
            "Can I make Glass Harbor if I stay until Neon Orchard finishes?",
            "Can I catch Glass Harbor once Neon Orchard wraps up?",
            "After Neon Orchard finishes, can I still get into Glass Harbor?",
            "Neon Orchard ends, then can I catch Glass Harbor?",
            "Can I catch Glass Harbor after Neon Orchard’s set ends?",
        ):
            with self.subTest(question=question):
                result = await store.answer(question)
                self.assertEqual(result["state"], "calculate")
                self.assertIn("20:52", result["message"])
                self.assertIn("7 minutes late", result["message"])
                self.assertCountEqual([row["id"] for row in result["sources"]], ["S01", "U03", "W05", "V04"])

        for question in (
            "Can I catch Glass Harbor before Neon Orchard finishes?",
            "Can I catch Glass Harbor until Neon Orchard ends?",
            "Can I stay until Neon Orchard or Glass Harbor finishes and still catch Glass Harbor?",
        ):
            with self.subTest(question=question):
                result = await store.answer(question)
                self.assertEqual(result["state"], "clarify")
                self.assertEqual(result["sources"], [])
                self.assertEqual(result["timeline"], [])

    async def test_transfer_roles_with_connectives_and_mixed_endpoints(self):
        store = FixtureStore()
        positives = (
            ("I am leaving Dune Stage at 20:05 for Glasshouse. Can I enter?", "20:17", {"W05", "V04"}),
            ("Can I watch the finale of Neon Orchard and make it in time for Glass Harbor?",
             "20:52", {"S01", "U03", "W05", "V04"}),
            ("Once Neon Orchard finishes, will I be in time for Glass Harbor?",
             "20:52", {"S01", "U03", "W05", "V04"}),
            ("Will I be in time for Glass Harbor if I see the closing number of Neon Orchard?",
             "20:52", {"S01", "U03", "W05", "V04"}),
            ("Can I reach Glasshouse after watching the final song of Neon Orchard?",
             "20:52", {"S01", "W05", "V04"}),
            ("Can I make it to Glass Harbor if I leave Dune Stage at 20:30?",
             "20:42", {"U03", "W05", "V04"}),
        )
        for question, arrival, sources in positives:
            with self.subTest(question=question):
                result = await store.answer(question)
                self.assertEqual(result["state"], "calculate", result["message"])
                self.assertIn(arrival, result["message"])
                self.assertEqual({row["id"] for row in result["sources"]}, sources)
                self.assertIn(arrival, [event["time"] for event in result["timeline"]])

        fixture = json.loads(RAW)
        fixture["records"].append({
            "id": "ENTRY-DUNE", "kind": "entry", "venue": "Dune Stage", "last_entry": "22:00",
            "text": "Dune Stage admits arrivals through 22:00 inclusive.",
            "published_at": "2027-07-16T10:00:00+01:00",
        })
        missing_walk = FixtureStore(json.dumps(fixture).encode())
        for question in (
            "When Glass Harbor ends, could I walk to Dune Stage before it closes for entry?",
            "Could I reach Dune Stage before last entry once Glass Harbor finishes?",
        ):
            result = await missing_walk.answer(question)
            self.assertEqual(result["state"], "unknown")
            self.assertIn("walking time from Glasshouse to Dune Stage", result["message"])
            self.assertNotIn("22:00", result["message"])
            self.assertEqual([row["id"] for row in result["sources"]], ["U03"])
            self.assertEqual(result["timeline"], [])

        for question in (
            "Should I watch the finale of Neon Orchard or catch Glass Harbor?",
            "Can I walk between Neon Orchard and Glasshouse before last entry?",
        ):
            result = await store.answer(question)
            self.assertEqual(result["state"], "clarify")
            self.assertEqual(result["sources"], [])

    async def test_exact_bag_references_require_an_active_bag_topic(self):
        store = FixtureStore()
        context = (await store.answer("What is the backpack limit at Main Field?"))["_context"]
        for question, verdict in (
            ("What about a 16 litre one?", "No."),
            ("Would a small 15 litre one be allowed here?", "Yes."),
            ("Are compact 16 litre ones permitted there?", "No."),
            ("Is it okay to bring a 15 litre one at Main Field?", "Yes."),
            ("Here, is a regular 15 litre backpack allowed?", "Yes."),
            ("Is mine 16 litres?", "clarify"),
            ("Would an approximately 15 litre one be allowed here?", "clarify"),
            ("What about a 14 to 16 litre one?", "clarify"),
        ):
            with self.subTest(question=question):
                answer = await store.answer(question, context)
                if verdict == "clarify":
                    self.assertEqual(answer["state"], "clarify", answer["message"])
                else:
                    self.assertEqual(answer["state"], "answer", answer["message"])
                    self.assertTrue(answer["message"].startswith(verdict), answer["message"])
                self.assertEqual([row["id"] for row in answer["sources"]], ["V07"])

        for initial in (None, {"day": "2027-07-17", "venue": "main-field"}):
            answer = await store.answer("What about a 16 litre one here?", initial)
            self.assertEqual(answer["state"], "clarify")
            self.assertEqual(answer["sources"], [])
        switched = await store.answer("What about Glasshouse instead?", context)
        result = await store.answer("Would a 15 litre one be allowed there?", switched["_context"])
        self.assertIn("Backpacks are prohibited at Glasshouse", result["message"])
        self.assertEqual([row["id"] for row in result["sources"]], ["V06"])

    async def test_transfer_roles_accept_set_end_and_entry_connectives(self):
        store = FixtureStore()
        for question, source_ids in (
            ("Would I catch Glass Harbor after Neon Orchard’s performance is over?",
             {"S01", "U03", "W05", "V04"}),
            ("Once the set by Neon Orchard comes to an end, can I catch Glass Harbor?",
             {"S01", "U03", "W05", "V04"}),
            ("As soon as the performance of Neon Orchard is done, can I make it to Glass Harbor?",
             {"S01", "U03", "W05", "V04"}),
            ("Could I hear Neon Orchard finish and still catch Glass Harbor?",
             {"S01", "U03", "W05", "V04"}),
            ("When Neon Orchard finishes, can I still get in over at Glasshouse?",
             {"S01", "W05", "V04"}),
            ("Will they let me in over at Glasshouse once Neon Orchard’s show ends?",
             {"S01", "W05", "V04"}),
        ):
            with self.subTest(question=question):
                answer = await store.answer(question)
                self.assertEqual(answer["state"], "calculate", answer["message"])
                self.assertIn("20:52", answer["message"])
                self.assertEqual({row["id"] for row in answer["sources"]}, source_ids)
        unclear = await store.answer("Can I catch Glass Harbor before Neon Orchard’s performance is over?")
        self.assertEqual(unclear["state"], "clarify")
        self.assertEqual(unclear["sources"], [])
