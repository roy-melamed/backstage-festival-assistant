"""Offline tests for the suggested next question."""
import json
import unittest
from copy import deepcopy
from uuid import uuid4

from httpx import ASGITransport, AsyncClient

from backstage.api import SUGGESTIONS, answerable, create_app

from test_api_postgres import SessionStore

TRANSFER = "Can I stay to the end of Neon Orchard and still get into Glass Harbor?"
BACKPACK = "What about my backpack?"


class QuotaStore(SessionStore):
    def __init__(self):
        super().__init__()
        self.buckets = []
        self.full = None

    async def reserve(self, bucket, *args):
        self.buckets.append(bucket)
        return not (self.full and bucket.startswith(self.full))


class Suggestion(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store = QuotaStore()
        self.client = await self.open(create_app(self.store))

    async def open(self, app):
        client = AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost:8000")
        await client.__aenter__()
        self.addAsyncCleanup(client.__aexit__, None, None, None)
        return client

    async def suggest(self, asked=(), revision=0, conversation=None, client=None):
        response = await (client or self.client).post("/api/suggestion", json={
            "asked": list(asked), "revision": revision, "conversation": conversation,
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("set-cookie", response.headers)
        return response.json()

    async def chat(self, message):
        response = await self.client.post("/api/chat", json={
            "message": message, "revision": 0, "conversation": None, "turn_id": str(uuid4()),
        })
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def test_first_suggestion_changes_nothing(self):
        self.assertEqual(await self.suggest(), {"suggestion": TRANSFER})
        self.assertEqual(self.store.sessions, {})
        self.assertEqual([bucket.split(":")[0] for bucket in self.store.buckets],
                         ["suggestions", "suggestion-peer"])

    async def test_backpack_follow_up_keeps_revision_and_context(self):
        first = await self.chat(TRANSFER)
        before = deepcopy(self.store.sessions)
        reply = await self.suggest([TRANSFER], first["revision"], first["conversation"])
        self.assertEqual(reply, {"suggestion": BACKPACK})
        self.assertEqual(self.store.sessions, before)

    async def test_stale_conversation_is_treated_as_new(self):
        first = await self.chat(TRANSFER)
        for revision, conversation in ((0, first["conversation"]), (1, "a" * 64)):
            reply = await self.suggest([TRANSFER], revision, conversation)
            self.assertNotIn(reply["suggestion"], {None, TRANSFER, BACKPACK})

    async def test_no_repeats(self):
        first = await self.chat(TRANSFER)
        asked = []
        while True:
            reply = await self.suggest(asked[-10:], first["revision"], first["conversation"])
            if reply["suggestion"] is None:
                break
            self.assertNotIn(reply["suggestion"], asked)
            asked.append(reply["suggestion"])
        self.assertEqual(asked, list(SUGGESTIONS))
        reply = await self.suggest([f"  {TRANSFER.upper()} "])
        self.assertNotEqual(reply["suggestion"], TRANSFER)

    async def test_every_fixed_question_is_answerable(self):
        await self.chat(TRANSFER)
        context = next(iter(self.store.sessions.values()))[1]
        snapshot = await self.store.snapshot(0)
        self.assertGreaterEqual(len(SUGGESTIONS), 6)
        for question in SUGGESTIONS:
            with self.subTest(question=question):
                self.assertTrue(await answerable(self.store, snapshot, context, question, 0))

    async def test_unanswerable_question_is_skipped(self):
        self.store.rows = [row for row in self.store.rows if row["id"] != "W05"]
        # No walking time makes the transfer unknown; without context the backpack question is unclear.
        self.assertEqual(await self.suggest(), {"suggestion": SUGGESTIONS[2]})

    async def test_malformed_requests(self):
        valid = {"asked": [], "revision": 0, "conversation": None}
        bodies = [
            [], {"revision": 0}, {"asked": []},
            {**valid, "asked": "question"}, {**valid, "asked": [1]},
            {**valid, "asked": ["a"] * 11}, {**valid, "asked": ["a" * 201]},
            {**valid, "revision": True}, {**valid, "revision": 1},
            {**valid, "conversation": "short"},
        ]
        json_type = {"content-type": "application/json"}
        requests = [{"content": json.dumps(body), "headers": json_type} for body in bodies]
        requests += [
            {"content": "{", "headers": json_type},
            {"content": b" " * 13000, "headers": json_type},
            {"content": json.dumps(valid), "headers": {"content-type": "text/plain"}},
            {"json": valid, "headers": {"origin": "https://another.test"}},
        ]
        for request in requests:
            with self.subTest(request=str(request)[:100]):
                response = await self.client.post("/api/suggestion", **request)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json(), {"suggestion": None})

    async def test_used_up_limits(self):
        for bucket in ("suggestions", "suggestion-peer:"):
            self.store.full = bucket
            self.assertEqual(await self.suggest(), {"suggestion": None})

    async def test_database_failure(self):
        class FailedDatabase:
            async def snapshot(self, deadline):
                raise RuntimeError("private database details")

        client = await self.open(create_app(FailedDatabase()))
        self.assertEqual(await self.suggest(client=client), {"suggestion": None})

    async def test_demo_mode(self):
        client = await self.open(create_app(self.store, demo=True))
        self.assertEqual(await self.suggest(client=client), {"suggestion": None})
        self.assertEqual(self.store.buckets, [])


if __name__ == "__main__":
    unittest.main()
