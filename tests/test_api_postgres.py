"""Integration suite for an isolated, local pgvector database and offline embeddings."""
import asyncio
import json
import os
import unittest
from pathlib import Path
from uuid import uuid4

from backstage.providers import OfflineEmbeddings

from test_turn import CASES, RAW, FixtureStore


@unittest.skipUnless(os.environ.get("BACKSTAGE_DB_TEST") == "1", "requires isolated local pgvector")
class PostgresAPI(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg
        from backstage.storage import ingest

        cls.dsn = os.environ["DATABASE_URL"]
        cls.ingest = staticmethod(ingest)
        cls.embeddings = OfflineEmbeddings()
        with psycopg.connect(cls.dsn) as conn:
            conn.execute(
                Path("backstage/schema.sql").read_text()
            )
            conn.execute("TRUNCATE quotas, sessions RESTART IDENTITY CASCADE")
        cls.ingest(cls.dsn, RAW, cls.embeddings)

    async def asyncSetUp(self):
        from httpx import ASGITransport, AsyncClient
        from backstage.api import create_app
        from backstage.storage import Database

        self.database = Database(self.dsn)
        self.transport = ASGITransport(app=create_app(self.database))
        self.client = AsyncClient(transport=self.transport, base_url="https://sidewave.test")
        await self.client.__aenter__()
        self.addAsyncCleanup(self.client.__aexit__, None, None, None)

    async def chat(self, message, revision=0, **kwargs):
        return await self.client.post("/api/chat", json={
            "message": message, "revision": revision, "turn_id": str(uuid4()),
        }, **kwargs)

    async def test_public_cases_through_api(self):
        for case in CASES:
            with self.subTest(case=case["id"]):
                self.client.cookies.clear()
                revision = 0
                for message in case["turns"]:
                    response = await self.chat(message, revision)
                    self.assertEqual(response.status_code, 200, response.text)
                    result = response.json()
                    revision = result["revision"]
                self.assertEqual(result["state"], case["action"])
                self.assertCountEqual([item["id"] for item in result["sources"]], case["sources"])

    async def test_session_isolation_and_concurrent_revision(self):
        first = await self.chat(CASES[0]["turns"][0])
        self.assertEqual(first.status_code, 200)
        cookie = first.headers["set-cookie"]
        for flag in ("Secure", "HttpOnly", "SameSite=strict"):
            self.assertIn(flag, cookie)
        self.assertEqual((await self.client.get("/api/session")).json(), {"revision": 1})
        replies = await asyncio.gather(*[self.chat("What about my backpack?", 1) for _ in range(2)])
        self.assertCountEqual([reply.status_code for reply in replies], [200, 409])
        self.client.cookies.clear()
        self.assertEqual((await self.chat("What about my backpack?")).json()["state"], "clarify")

    async def test_request_guards_and_readiness(self):
        self.assertEqual((await self.client.get("/health/live")).status_code, 200)
        self.assertEqual((await self.client.get("/health/ready")).status_code, 200)
        self.assertEqual((await self.client.get("/")).status_code, 200)
        self.assertEqual((await self.chat("a" * 2001)).status_code, 400)
        self.assertEqual((await self.chat("a", headers={"origin": "https://another.test"})).status_code, 400)
        self.assertEqual((await self.client.post("/api/chat", content=b" " * 13000,
                                               headers={"content-type": "application/json"})).status_code, 400)
        for revision in range(12):
            self.assertEqual((await self.chat("Backpack at Glasshouse?", revision)).status_code, 200)
        self.assertEqual((await self.chat("Backpack at Glasshouse?", 12)).status_code, 429)

    async def test_reingest_failed_batch_and_rollback(self):
        import psycopg

        loop = asyncio.get_running_loop()
        current = await self.database.snapshot(loop.time() + 1)
        self.ingest(self.dsn, RAW, self.embeddings)
        query = "SELECT count(*) FROM records WHERE digest = %s"
        count = await self.database.query(query, (current["storage_key"],), deadline=loop.time() + 1)
        self.assertEqual(count, [(8,)])

        changed = json.loads(RAW)
        changed["as_of"] = "2027-07-17T16:09:00+01:00"
        new_raw = json.dumps(changed).encode()

        class BrokenEmbeddings:
            model = "broken-test"
            def embed_documents(self, texts):
                return [[1.0, 2.0]] * (len(texts) - 1)

        with self.assertRaises(ValueError):
            self.ingest(self.dsn, new_raw, BrokenEmbeddings())
        self.assertEqual(await self.database.snapshot(loop.time() + 1), current)
        self.ingest(self.dsn, new_raw, self.embeddings)
        try:
            answer = await self.chat("When does Glass Harbor play?")
            self.assertEqual([row["id"] for row in answer.json()["sources"]], ["S02"])
        finally:
            with psycopg.connect(self.dsn) as conn:
                conn.execute("UPDATE activation SET digest = previous, previous = digest")
        self.assertEqual(await self.database.snapshot(loop.time() + 1), current)

    async def test_database_failure_returns_sanitized_unavailable(self):
        from httpx import ASGITransport, AsyncClient
        from backstage.api import create_app

        class FailedDatabase:
            async def snapshot(self, deadline):
                raise RuntimeError("private database details")

        async with AsyncClient(transport=ASGITransport(app=create_app(FailedDatabase())),
                               base_url="https://sidewave.test") as client:
            response = await client.post("/api/chat", json={
                "message": "When does Glass Harbor play?", "revision": 0, "turn_id": str(uuid4()),
            })
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["state"], "unavailable")
        self.assertNotIn("private database details", response.text)


class SessionStore(FixtureStore):
    def __init__(self, raw=RAW):
        super().__init__(raw)
        self.sessions = {}

    async def snapshot(self, deadline):
        return {**self.metadata, "model": OfflineEmbeddings.model}

    async def rank(self, *args, **kwargs):
        return []

    async def reserve(self, *args):
        return True

    async def new_session(self, sid, deadline):
        self.sessions[sid] = (0, {})

    async def session(self, sid, deadline):
        return self.sessions.get(sid)

    async def commit_turn(self, sid, revision, turn_id, context, rate, deadline):
        if self.sessions[sid][0] != revision:
            return False
        self.sessions[sid] = (revision + 1, {**context, "_rate": rate})
        return True


class BrowserSessionContract(unittest.IsolatedAsyncioTestCase):
    async def test_loopback_follow_up_and_stale_transcript(self):
        from httpx import ASGITransport, AsyncClient
        from backstage.api import create_app

        async with AsyncClient(transport=ASGITransport(app=create_app(SessionStore())),
                               base_url="http://localhost:8000") as client:
            async def send(message, revision=0, conversation=None):
                return await client.post("/api/chat", json={
                    "message": message, "revision": revision, "conversation": conversation,
                    "turn_id": str(uuid4()),
                })

            initial = await send(CASES[0]["turns"][0])
            self.assertEqual(initial.status_code, 200, initial.text)
            self.assertIn("HttpOnly", initial.headers["set-cookie"])
            first = initial.json()
            follow_up = await send("What about my backpack?", first["revision"], first["conversation"])
            self.assertEqual(follow_up.status_code, 200, follow_up.text)
            self.assertIn("Backpacks are prohibited at Glasshouse.", follow_up.json()["message"])
            stale_revision = await send("What about my backpack?", first["revision"], first["conversation"])
            self.assertEqual(stale_revision.status_code, 409)

            other_tab = await send("Can I still enter Glasshouse at 20:45?")
            self.assertEqual(other_tab.status_code, 200, other_tab.text)
            self.assertNotEqual(first["conversation"], other_tab.json()["conversation"])
            stale_transcript = await send("What about my backpack?", first["revision"], first["conversation"])
            self.assertEqual(stale_transcript.status_code, 409)
            self.assertIn("stale", stale_transcript.json()["message"])

    async def test_synthetic_dates_transfers_entry_and_bag_followups(self):
        from httpx import ASGITransport, AsyncClient
        from backstage.api import create_app

        fixture = json.loads(RAW)
        fixture["records"].extend([
            {"id": "S20", "kind": "set", "day": "2027-07-18", "act_id": "neon-orchard",
             "artist": "Neon Orchard", "venue": "Dune Stage", "start": "18:00", "end": "18:30",
             "text": "Neon Orchard plays at Dune Stage from 18:00 to 18:30.",
             "published_at": "2027-07-16T10:00:00+01:00"},
            {"id": "W20", "kind": "walk", "origin": "Jetty", "venue": "Glasshouse", "minutes": 5,
             "text": "The walk from Jetty to Glasshouse takes 5 minutes.",
             "published_at": "2027-07-16T10:00:00+01:00"},
            {"id": "W21", "kind": "walk", "origin": "Glasshouse", "venue": "Main Field", "minutes": 2,
             "text": "The walk from Glasshouse to Main Field takes 2 minutes.",
             "published_at": "2027-07-16T10:00:00+01:00"},
        ])
        store = SessionStore(json.dumps(fixture).encode())
        async with AsyncClient(transport=ASGITransport(app=create_app(store)),
                               base_url="http://localhost:8000") as client:
            async def send(question, previous=None):
                response = await client.post("/api/chat", json={
                    "message": question, "revision": previous["revision"] if previous else 0,
                    "conversation": previous["conversation"] if previous else None,
                    "turn_id": str(uuid4()),
                })
                self.assertEqual(response.status_code, 200, response.text)
                return response.json()

            sunday = await send("When does Neon Orchard play on Sunday?")
            self.assertEqual([row["id"] for row in sunday["sources"]], ["S20"])
            missing = await send("When does Neon Orchard play on Monday?", sunday)
            self.assertEqual(missing["state"], "unknown")
            self.assertIn("2027-07-19", missing["message"])
            self.assertEqual(missing["sources"], [])
            missing_on_saturday = await send("When do Glass Harbor DJs play on Sunday?")
            self.assertEqual(missing_on_saturday["state"], "unknown")
            self.assertEqual(missing_on_saturday["sources"], [])

            transfer = await send("If I leave Neon Orchard at 8:34 pm can I still catch Glass Harbor?")
            self.assertEqual(transfer["state"], "calculate")
            self.assertIn("20:46", transfer["message"])
            self.assertIn("1 minute late", transfer["message"])
            self.assertIn({"time": "20:34", "label": "Your departure", "sources": []}, transfer["timeline"])
            venues = await send("If I leave Jetty at 8:41 p.m. can I get into Glasshouse?")
            self.assertIn("1 minute late", venues["message"])
            self.assertCountEqual([row["id"] for row in venues["sources"]], ["W20", "V04"])
            no_route = await send("If I leave Main Field at 20:34 can I get into Glasshouse?")
            self.assertEqual(no_route["state"], "unknown")
            self.assertIn("can’t determine whether you’ll make last entry", no_route["message"])
            self.assertEqual(no_route["timeline"], [])
            self.assertEqual(no_route["sources"], [])
            ambiguous_departure = await send(
                "Can I leave Neon Orchard and arrive at Glass Harbor at 8:46 pm?")
            self.assertEqual(ambiguous_departure["state"], "clarify")
            self.assertEqual(ambiguous_departure["sources"], [])

            at_cutoff = await send("Will they let me in at Glasshouse at quarter to 9 pm?")
            self.assertIn("Yes. Glasshouse admits arrivals through 20:45", at_cutoff["message"])
            too_late = await send("Can I still get into Glasshouse at 8.46 tonight?")
            self.assertIn("1 minute after last entry", too_late["message"])
            last_entry = await send("When do the doors close at Glasshouse?")
            self.assertIn("20:45, inclusive", last_entry["message"])
            not_sure = await send("Will they let me in at Glasshouse at quarter to nine?")
            self.assertEqual(not_sure["state"], "clarify")

            first = await send("Can I bring my backpack to Glasshouse?")
            switched = await send("What about Main Field instead?", first)
            self.assertEqual([row["id"] for row in switched["sources"]], ["V07"])
            size = await send("12L", switched)
            self.assertTrue(size["message"].startswith("Yes. Main Field"))
            self.assertEqual([row["id"] for row in size["sources"]], ["V07"])
            back = await send("Can I enter Glasshouse at 20:45?", size)
            prohibited = await send("What about 11 litres?", back)
            self.assertIn("Backpacks are prohibited at Glasshouse", prohibited["message"])
            unknown_cutoff = await send("When do the doors close at Main Field?", prohibited)
            self.assertEqual(unknown_cutoff["state"], "unknown")
            switched_size = await send("12 litres", unknown_cutoff)
            self.assertTrue(switched_size["message"].startswith("Yes. Main Field"))
            self.assertEqual([row["id"] for row in switched_size["sources"]], ["V07"])
            no_policy = await send("What can I carry into Jetty?")
            self.assertEqual(no_policy["state"], "unknown")
            self.assertIn("bag rules at Jetty", no_policy["message"])
            self.assertEqual(no_policy["sources"], [])
            purse = await send("Are purses allowed at Jetty?")
            self.assertEqual(purse["state"], "unknown")
            self.assertEqual(purse["sources"], [])

    async def test_route_roles_and_entry_bounds_through_chat(self):
        from httpx import ASGITransport, AsyncClient
        from backstage.api import create_app

        fixture = json.loads(RAW)
        fixture["records"].append({
            "id": "W22", "kind": "walk", "origin": "Glasshouse", "venue": "Dune Stage",
            "minutes": 3, "text": "The walk from Glasshouse to Dune Stage takes 3 minutes.",
            "published_at": "2027-07-16T10:00:00+01:00",
        })
        store = SessionStore(json.dumps(fixture).encode())
        async with AsyncClient(transport=ASGITransport(app=create_app(store)),
                               base_url="http://localhost:8000") as client:
            async def send(question):
                response = await client.post("/api/chat", json={
                    "message": question, "revision": 0, "conversation": None, "turn_id": str(uuid4()),
                })
                self.assertEqual(response.status_code, 200, response.text)
                return response.json()

            for question in (
                "Can I get into Glasshouse if I leave Dune Stage at 20:32?",
                "If I leave Dune Stage at 20:32, can I still enter Glasshouse?",
            ):
                answer = await send(question)
                self.assertEqual(answer["state"], "calculate")
                self.assertIn("20:44", answer["message"])
                self.assertCountEqual([row["id"] for row in answer["sources"]], ["W05", "V04"])
            for question, source in (
                ("How long is the walk to Glasshouse from Dune Stage?", "W05"),
                ("How long is the walk to Dune Stage from Glasshouse?", "W22"),
            ):
                answer = await send(question)
                self.assertEqual([row["id"] for row in answer["sources"]], [source])
            for question in (
                "Can I still get into Glasshouse and Dune Stage if I leave at 20:32?",
                "How long is the walk between Dune Stage and Glasshouse?",
                "Can I get into Glasshouse if I leave Dune Stage around 20:32?",
            ):
                answer = await send(question)
                self.assertEqual(answer["state"], "clarify")
                self.assertEqual(answer["sources"], [])

            for phrase, state, prefix in (
                ("at 20:45", "calculate", "Yes."),
                ("after 20:45", "calculate", "No."),
                ("before 20:45", "calculate", "Yes."),
                ("by 20:45", "calculate", "Yes."),
                ("after 20:44", "clarify", "Last entry"),
                ("before 20:46", "clarify", "Last entry"),
                ("at or after 20:45", "clarify", "Last entry"),
                ("at 20:45 or later", "clarify", "Last entry"),
                ("around 20:45", "clarify", "Last entry"),
                ("not before 20:45", "clarify", "Last entry"),
                ("above 20:45", "clarify", "Last entry"),
                ("towards 20:45", "clarify", "Last entry"),
                ("approximately after 20:45", "clarify", "Last entry"),
            ):
                with self.subTest(phrase=phrase):
                    answer = await send(f"Can I enter Glasshouse {phrase}?")
                    self.assertEqual(answer["state"], state)
                    self.assertTrue(answer["message"].startswith(prefix), answer["message"])
                    self.assertEqual([row["id"] for row in answer["sources"]], ["V04"])

    async def test_movement_entry_and_capacity_with_independent_records(self):
        from httpx import ASGITransport, AsyncClient
        from backstage.api import create_app

        published = "2027-07-16T11:00:00+01:00"
        records = [
            dict(id="T01", kind="set", act_id="iris-relay", artist="Iris Relay", venue="Copper Court",
                 start="18:50", end="19:43", text="Iris Relay plays at Copper Court from 18:50 to 19:43."),
            dict(id="T02", kind="set", act_id="velvet-tide", artist="Velvet Tide", venue="Lantern Hall",
                 start="20:00", end="20:40", text="Velvet Tide plays at Lantern Hall from 20:00 to 20:40."),
            dict(id="T03", kind="walk", origin="Copper Court", venue="Lantern Hall", minutes=9,
                 text="The walk from Copper Court to Lantern Hall takes 9 minutes."),
            dict(id="T04", kind="entry", venue="Lantern Hall", last_entry="19:52",
                 text="Lantern Hall admits arrivals through 19:52 inclusive."),
            dict(id="T05", kind="walk", origin="Lantern Hall", venue="River Deck", minutes=4,
                 text="The walk from Lantern Hall to River Deck takes 4 minutes."),
            dict(id="T06", kind="bags", venue="Copper Court", backpacks=True, max_backpack_litres=9,
                 text="Copper Court allows small backpacks up to 9 litres."),
            dict(id="T07", kind="bags", venue="Lantern Hall", backpacks=True, max_backpack_litres=14,
                 text="Lantern Hall allows small backpacks up to 14 litres."),
            dict(id="T08", kind="bags", venue="River Deck", backpacks=False,
                 text="No backpacks inside River Deck. Small hand-carried bags up to A4 size are permitted."),
        ]
        fixture = dict(festival="Harbour Lights", day="2027-07-17", timezone="Europe/London",
                       as_of="2027-07-17T17:00:00+01:00",
                       records=[dict(row, published_at=published) for row in records])
        store = SessionStore(json.dumps(fixture).encode())
        async with AsyncClient(transport=ASGITransport(app=create_app(store)),
                               base_url="http://localhost:8000") as client:
            async def send(question, previous=None):
                response = await client.post("/api/chat", json={
                    "message": question, "revision": previous["revision"] if previous else 0,
                    "conversation": previous["conversation"] if previous else None,
                    "turn_id": str(uuid4()),
                })
                self.assertEqual(response.status_code, 200, response.text)
                return response.json()

            for question, arrival, verdict in (
                ("I’m starting my walk at Copper Court at 19:41. Will they let me in at Lantern Hall?",
                 "19:50", "Yes,"),
                ("Can I make it over to Lantern Hall if I set off from just outside Copper Court at 19:43?",
                 "19:52", "Yes,"),
                ("At 19:44 I'll head over from Copper Court. Can I still get into Lantern Hall?",
                 "19:53", "No."),
                ("From Copper Court at 19:43, can I make it into Lantern Hall?", "19:52", "Yes,"),
                ("I'm currently at Copper Court. If I leave at 19:41, can I enter Lantern Hall?",
                 "19:50", "Yes,"),
                ("Can I make it over to Velvet Tide once Iris Relay has finished?", "19:52", "Yes,"),
            ):
                with self.subTest(question=question):
                    result = await send(question)
                    self.assertEqual(result["state"], "calculate")
                    self.assertTrue(result["message"].startswith(verdict))
                    self.assertIn(arrival, result["message"])
                    self.assertTrue({"T03", "T04"} <= {row["id"] for row in result["sources"]})
            ambiguous = await send("Can I still get in if I'm at Lantern Hall and Copper Court?")
            self.assertEqual(ambiguous["state"], "clarify")
            self.assertEqual(ambiguous["sources"], [])
            for question in (
                "Will they let me in at Lantern Hall if I’m heading over from River Deck?",
                "Is admission at Lantern Hall possible from River Deck?",
                "Can I get into River Deck if I leave Lantern Hall at 19:40?",
            ):
                result = await send(question)
                self.assertEqual(result["state"], "unknown")
                self.assertEqual(result["timeline"], [])
                self.assertEqual(result["sources"], [])
                self.assertTrue("walking time" in result["message"] or "last entry" in result["message"])
            cutoff = await send("When do they stop admitting people at Lantern Hall?")
            self.assertIn("19:52", cutoff["message"])
            self.assertEqual([row["id"] for row in cutoff["sources"]], ["T04"])

            first = await send("What is the backpack limit at Copper Court?")
            switched = await send("What about Lantern Hall instead?", first)
            at_limit = await send("Mine is rated for 14 litres of capacity.", switched)
            self.assertTrue(at_limit["message"].startswith("Yes. Lantern Hall"))
            self.assertEqual([row["id"] for row in at_limit["sources"]], ["T07"])
            over = await send("It actually holds 15L when full.", at_limit)
            self.assertTrue(over["message"].startswith("No. Lantern Hall"))
            self.assertEqual([row["id"] for row in over["sources"]], ["T07"])
            switched_back = await send("What about 14 litres at Copper Court?", over)
            self.assertTrue(switched_back["message"].startswith("No. Copper Court"))
            self.assertEqual([row["id"] for row in switched_back["sources"]], ["T06"])
            range_reply = await send("Mine holds between 8 or 11 litres.", switched_back)
            self.assertEqual(range_reply["state"], "clarify")
            new_topic = await send("When does Velvet Tide play?", range_reply)
            topic_reply = await send("Mine holds 14 litres.", new_topic)
            self.assertEqual(topic_reply["state"], "clarify")
            self.assertEqual(topic_reply["sources"], [])
            dated_bag = await send("Can I take my backpack into Lantern Hall?")
            wrong_day = await send("Mine holds 14 litres tomorrow.", dated_bag)
            self.assertEqual(wrong_day["state"], "clarify")
            self.assertEqual(wrong_day["sources"], [])
            hand_carried = await send("Can I take a hand-carried bag into River Deck?")
            dimensions = await send("It has a capacity of 8 litres.", hand_carried)
            self.assertEqual(dimensions["state"], "clarify")
            self.assertIn("no larger than A4", dimensions["message"])
            self.assertEqual([row["id"] for row in dimensions["sources"]], ["T08"])
            unbound = await send("Mine holds 14 litres.")
            self.assertEqual(unbound["state"], "clarify")
            self.assertEqual(unbound["sources"], [])

    async def test_capacity_requires_one_exact_measurement(self):
        from httpx import ASGITransport, AsyncClient
        from backstage.api import create_app

        async with AsyncClient(transport=ASGITransport(app=create_app(SessionStore())),
                               base_url="http://localhost:8000") as client:
            async def send(question, previous=None):
                response = await client.post("/api/chat", json={
                    "message": question, "revision": previous["revision"] if previous else 0,
                    "conversation": previous["conversation"] if previous else None,
                    "turn_id": str(uuid4()),
                })
                self.assertEqual(response.status_code, 200, response.text)
                return response.json()

            for question in (
                "Mine is about 15 litres.",
                "Mine holds a minimum of 12 litres.",
                "Mine holds between 12 and 18 litres.",
                "Mine is 12 to 18 litres.",
                "Mine holds no more than 15 litres.",
                "Mine could be 12 or 15 litres.",
                "Mine is 12 litres or 15 litres.",
                "Mine is 15 litres, not 18.",
                "Mine isn't 15 litres.",
                "Mine is 1,015 litres.",
                "Mine is 15,5 litres.",
                "Mine holds 14..5 litres.",
                "Mine is 1/2 litre.",
                "Mine is - 15 litres.",
                "Mine is ~15L.",
                "Mine is ≤ 15 L.",
                "Mine is 15 litres 2027 07 17.",
                "Mine holds 0 litres.",
                "Can I bring an approximately 15-litre backpack into Main Field?",
            ):
                with self.subTest(question=question):
                    context = await send("What is the backpack limit at Main Field?")
                    context = await send(question, context)
                    self.assertEqual(context["state"], "clarify", context["message"])
                    self.assertIn("exact capacity", context["message"])
                    self.assertEqual([row["id"] for row in context["sources"]], ["V07"])
            context = await send("What is the backpack limit at Main Field?")
            for question, verdict in (
                ("15 litres for mine.", "Yes."),
                ("Mine holds 15.1 litres.", "No."),
                ("It is 15 litres.", "Yes."),
                ("Mine, 15 litres.", "Yes."),
                ("Can I bring a 16-litre backpack to Main Field?", "No."),
            ):
                with self.subTest(question=question):
                    context = await send(question, context)
                    self.assertEqual(context["state"], "answer", context["message"])
                    self.assertTrue(context["message"].startswith(verdict), context["message"])
                    self.assertEqual([row["id"] for row in context["sources"]], ["V07"])

            switched = await send("What about Glasshouse instead?", context)
            reply = await send("15 litres for mine.", switched)
            self.assertIn("Backpacks are prohibited at Glasshouse", reply["message"])
            self.assertEqual([row["id"] for row in reply["sources"]], ["V06"])
            entry = await send("Can I enter Glasshouse at 20:45?", reply)
            self.assertEqual(entry["state"], "calculate")
            self.assertTrue(entry["message"].startswith("Yes."))
            self.assertEqual([row["id"] for row in entry["sources"]], ["V04"])

    async def test_closing_events_venue_changes_and_partial_provenance(self):
        from httpx import ASGITransport, AsyncClient
        from backstage.api import create_app

        fixture = json.loads(RAW)
        cutoff = next(row for row in fixture["records"] if row["id"] == "V04")
        cutoff["last_entry"] = "20:52"
        cutoff["text"] = "Glasshouse admits arrivals through 20:52 inclusive."
        store = SessionStore(json.dumps(fixture).encode())
        async with AsyncClient(transport=ASGITransport(app=create_app(store)),
                               base_url="http://localhost:8000") as client:
            async def send(question, previous=None):
                response = await client.post("/api/chat", json={
                    "message": question, "revision": previous["revision"] if previous else 0,
                    "conversation": previous["conversation"] if previous else None,
                    "turn_id": str(uuid4()),
                })
                self.assertEqual(response.status_code, 200, response.text)
                return response.json()

            for question in (
                "Can I catch Neon Orchard’s encore and then make it through the gates for Glass Harbor?",
                "Can we get in for Glass Harbor if we stay for Neon Orchard’s final song?",
                *(f"After Neon Orchard’s closing {term}, can we get in for Glass Harbor?"
                  for term in ("bar", "bars", "note", "notes", "chord", "chords")),
                "After Neon Orchard’s closing bars, can I arrive before the cutoff for Glass Harbor?",
                "Can I catch Glass Harbor’s encore after Neon Orchard’s last song?",
                "Can I get through the gates for Glass Harbor after I catch Neon Orchard’s encore?",
            ):
                with self.subTest(question=question):
                    result = await send(question)
                    self.assertEqual(result["state"], "calculate", result["message"])
                    self.assertTrue(result["message"].startswith("Yes,"))
                    self.assertIn("20:52", result["message"])
                    self.assertCountEqual([row["id"] for row in result["sources"]], ["S01", "U03", "W05", "V04"])

            for leave, arrival, verdict in (("20:39", "20:51", "Yes,"), ("20:41", "20:53", "No.")):
                result = await send(f"If I leave Neon Orchard at {leave}, can I get through the gates for Glass Harbor?")
                self.assertEqual(result["state"], "calculate", result["message"])
                self.assertTrue(result["message"].startswith(verdict))
                self.assertIn(arrival, result["message"])
            ambiguous = await send("Can I catch Neon Orchard’s encore and Glass Harbor’s last song?")
            self.assertEqual(ambiguous["state"], "clarify")
            self.assertEqual(ambiguous["sources"], [])

            for question, verdict in (
                ("If I head over to Main Field instead, can I bring a 12-litre backpack?", "Yes."),
                ("And if I go back to Main Field, is a 15L backpack okay?", "Yes."),
                ("Change of plans: Main Field. Would a small 16 litre backpack be allowed?", "No."),
                ("Instead of Glasshouse, I am going to Main Field. Will they allow my 15 litre backpack?", "Yes."),
                ("If we're switching to Main Field, is my 12 litre backpack okay?", "Yes."),
                ("Actually, I'm headed to Main Field instead. May I take a 16-litre backpack?", "No."),
                ("If it’s Main Field instead, is a 15-litre backpack allowed?", "Yes."),
            ):
                with self.subTest(question=question):
                    result = await send(question)
                    self.assertEqual(result["state"], "answer", result["message"])
                    self.assertTrue(result["message"].startswith(verdict))
                    self.assertEqual([row["id"] for row in result["sources"]], ["V07"])
            for question in (
                "If I go to Main Field instead, can I bring an approximately 15 litre backpack?",
                "If we switch to Main Field, would a 13 to 17 litre backpack be allowed?",
                "If I don't go to Main Field, can I bring a 12 litre backpack?",
                "If I go to Main Field or Glasshouse, can I bring a 12 litre backpack?",
                "And if I go back to Main Field or Glasshouse, is a 15L backpack okay?",
                "If I go to Main Field, can I bring a 12 litre backpack into Glasshouse?",
            ):
                result = await send(question)
                self.assertEqual(result["state"], "clarify", result["message"])

            store.rows = [row for row in store.rows if row["id"] != "W05"]
            question = "Can I catch Neon Orchard’s encore and then make it through the gates for Glass Harbor?"
            missing_walk = await send(question)
            self.assertEqual(missing_walk["state"], "unknown")
            self.assertIn("walking time from Dune Stage to Glasshouse", missing_walk["message"])
            self.assertCountEqual([row["id"] for row in missing_walk["sources"]], ["S01", "U03"])
            self.assertEqual(missing_walk["timeline"], [])
            store.rows = FixtureStore(json.dumps(fixture).encode()).rows
            store.rows = [row for row in store.rows if row["id"] != "V04"]
            missing_policy = await send(question)
            self.assertEqual(missing_policy["state"], "unknown")
            self.assertIn("last entry at Glasshouse", missing_policy["message"])
            self.assertEqual([row["id"] for row in missing_policy["sources"]], ["U03"])
            self.assertEqual(missing_policy["timeline"], [])
