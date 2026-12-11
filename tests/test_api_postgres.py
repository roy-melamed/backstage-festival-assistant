"""Integration suite for an isolated, local pgvector database and offline embeddings."""
import asyncio
import json
import os
import unittest
from pathlib import Path
from uuid import uuid4

from test_turn import CASES, RAW


@unittest.skipUnless(os.environ.get("BACKSTAGE_DB_TEST") == "1", "requires isolated local pgvector")
class PostgresAPI(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg
        from backstage.providers import OfflineEmbeddings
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


class BrowserSessionContract(unittest.IsolatedAsyncioTestCase):
    async def test_loopback_follow_up_and_stale_transcript(self):
        from httpx import ASGITransport, AsyncClient
        from backstage.api import create_app
        from backstage.providers import OfflineEmbeddings
        from test_turn import FixtureStore

        class SessionStore(FixtureStore):
            def __init__(self):
                super().__init__()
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
