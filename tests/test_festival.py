"""Verify the fictional source records and expected answers, independently of any LLM."""
import asyncio
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4
from zoneinfo import ZoneInfo

import psycopg
from httpx import ASGITransport, AsyncClient, Client, MockTransport, ReadTimeout, Response

from backstage.api import DEMO_BAGS, DEMO_PRESETS, DEMO_TRANSFER, configured_app, create_app, demo_prompt
from backstage.providers import LangChainProvider, OfflineEmbeddings
from backstage.storage import Database, ingest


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


def live_vector(value=1.0):
    return [value] + [0.0] * 1535


def demo_client(db, **kwargs):
    return AsyncClient(transport=ASGITransport(app=create_app(db, **kwargs)), base_url="https://sidewave.test")


class LocalDemo(unittest.IsolatedAsyncioTestCase):
    def test_presets_and_public_evidence(self):
        page = (ROOT / "backstage/static/index.html").read_text()
        script = (ROOT / "backstage/static/chat.js").read_text()
        for question, (expected, ids) in DEMO_PRESETS.items():
            self.assertIn(f'data-prompt="{question}"', page)
            sources = [{"id": key, "extract": RECORDS[key]["text"]} for key in sorted(ids)]
            prompt, verdict = demo_prompt(question, {"sources": sources})
            self.assertEqual(verdict, expected)
            self.assertLessEqual(len(prompt.encode()), 4096)
            for source in sources:
                self.assertIn(source["id"], prompt)
            with self.assertRaises(ValueError):
                demo_prompt(question, {"sources": sources[:-1]})
        self.assertIn('evidence("Sources", result.sources)', script)
        self.assertIn('followUp.addEventListener("click", submitPreset)', script)
        self.assertNotIn("OPENAI_API_KEY", page + script)

    def test_live_configuration_fails_closed(self):
        with patch.dict("os.environ", {"BACKSTAGE_DEMO": "1"}, clear=True):
            with self.assertRaises(RuntimeError):
                configured_app()

    def test_live_demo_without_key_fails_closed(self):
        environ = {"BACKSTAGE_DEMO": "1", "LIVE_PROVIDER_ENABLED": "1", "DAILY_PROVIDER_TOKEN_CAP": "7351"}
        with (patch.dict("os.environ", environ, clear=True),
              patch("backstage.api.LangChainProvider") as provider):
            with self.assertRaises(RuntimeError):
                configured_app()
        provider.assert_not_called()

    def test_provider_off_by_default(self):
        with (patch.dict("os.environ", {}, clear=True),
              patch("backstage.api.LangChainProvider") as provider,
              patch("backstage.api.create_app") as create):
            configured_app()
        provider.assert_not_called()
        self.assertIsNone(create.call_args.kwargs["provider"])
        self.assertEqual(create.call_args.kwargs["cap"], 0)

    def test_enabled_without_key_starts_without_provider(self):
        environ = {"LIVE_PROVIDER_ENABLED": "1", "DAILY_PROVIDER_TOKEN_CAP": "7351",
                   "EMBEDDING_MODEL": "embed-model-x", "CHAT_MODEL": "chat-model-x"}
        with (patch.dict("os.environ", environ, clear=True),
              patch("backstage.api.LangChainProvider") as provider,
              patch("backstage.api.create_app") as create,
              self.assertLogs("uvicorn.error", "WARNING") as logs):
            configured_app()
        provider.assert_not_called()
        self.assertIsNone(create.call_args.kwargs["provider"])
        self.assertEqual(len(logs.records), 1)
        for value in ("7351", "embed-model-x", "chat-model-x"):
            self.assertNotIn(value, logs.output[0])

    def test_enabled_with_key_builds_provider(self):
        environ = {"LIVE_PROVIDER_ENABLED": "1", "DAILY_PROVIDER_TOKEN_CAP": "7351",
                   "OPENAI_API_KEY": "offline-test-only", "EMBEDDING_MODEL": "embed-model-x",
                   "CHAT_MODEL": "chat-model-x"}
        with (patch.dict("os.environ", environ, clear=True),
              patch("backstage.api.LangChainProvider") as provider,
              patch("backstage.api.create_app") as create):
            configured_app()
        provider.assert_called_once_with("embed-model-x", "chat-model-x")
        self.assertIs(create.call_args.kwargs["provider"], provider.return_value)
        self.assertEqual(create.call_args.kwargs["cap"], 7351)

    async def test_default_and_live_preset_gate(self):
        db = AsyncMock()
        async with demo_client(db) as client:
            self.assertNotIn('data-demo="live"', (await client.get("/")).text)
        async with demo_client(db, demo=True) as client:
            self.assertIn('data-demo="live"', (await client.get("/")).text)
            for question, status in [("unlisted question", 400), (DEMO_TRANSFER, 503)]:
                response = await client.post("/api/chat", json={
                    "message": question, "turn_id": str(uuid4()), "revision": 0,
                })
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.json()["sources"], [])
        db.snapshot.assert_not_awaited()

    async def test_live_reservations_and_outages(self):
        for failure in ("embedding-budget", "embedding-outage", "answer-budget", "answer-outage",
                        "wrong-verdict", "changed-decision", "empty-rank", "success"):
            with self.subTest(failure=failure):
                db = AsyncMock()
                db.snapshot.return_value = {"model": "live"}
                db.rank.return_value = [] if failure == "empty-rank" else ["S01", "U03"]
                db.commit_turn.return_value = True
                events = []

                async def reserve(bucket, amount, cap, deadline):
                    if bucket == "provider-tokens":
                        self.assertGreater(amount, 0)
                        events.append("reserve")
                        return failure != ("embedding-budget" if len(events) == 1 else "answer-budget")
                    return True

                async def embed(message):
                    events.append("embed")
                    if failure == "embedding-outage":
                        raise TimeoutError
                    return live_vector()

                async def verdict(prompt):
                    events.append("answer")
                    if failure == "answer-outage":
                        raise TimeoutError
                    return "YES" if failure == "wrong-verdict" else "NO"

                db.reserve.side_effect = reserve
                provider = Mock(model="live", aembed_query=embed, demo_verdict=verdict)
                request = {"kind": "transfer", "acts": ["neon-orchard", "glass-harbor"],
                           "venues": [], "day": FESTIVAL["day"]}
                answer = {"state": "answer", "message": "No. Leave by 20:33.",
                          "sources": [{"id": key, "extract": RECORDS[key]["text"]}
                                      for key in sorted(DEMO_PRESETS[DEMO_TRANSFER][1])],
                          "timeline": [], "history": []}
                if failure == "changed-decision":
                    answer["message"] = "Yes. You have time."
                with (patch("backstage.api.resolve", return_value=request),
                      patch("backstage.api.Decision"),
                      patch("backstage.api.calculate", new=AsyncMock(return_value=answer)),
                      patch("backstage.api.validate", return_value=answer)):
                    async with demo_client(db, provider=provider, cap=10000, demo=True) as client:
                        response = await client.post("/api/chat", json={
                            "message": DEMO_TRANSFER, "revision": 0, "turn_id": str(uuid4()),
                        })
                self.assertEqual(response.status_code, 200 if failure == "success" else 503)
                expected = ["reserve", "embed", "reserve", "answer"]
                length = {"embedding-budget": 1, "embedding-outage": 2,
                          "empty-rank": 2, "changed-decision": 2, "answer-budget": 3}.get(failure, 4)
                self.assertEqual(events, expected[:length])
                if failure == "success":
                    self.assertEqual(response.json()["sources"], answer["sources"])
                    db.commit_turn.assert_awaited_once()
                else:
                    self.assertEqual(response.json()["sources"], [])
                    db.commit_turn.assert_not_awaited()

    async def test_bad_query_stops_before_rank_and_inference(self):
        invalid = [None, [], [1.0], live_vector() + [0.0], "1" * 1536, tuple(live_vector())]
        invalid.extend(live_vector(value) for value in (
            False, True, "1", None, [1.0], float("nan"), float("inf"), -float("inf"),
            0, -0.0, 1e-60, 1e-30, 1e35, 1e60, 10**400,
        ))
        for index, vector in enumerate(invalid):
            with self.subTest(index=index):
                db = AsyncMock()
                db.snapshot.return_value = {"model": "live"}
                db.reserve.return_value = True
                provider = Mock(model="live", aembed_query=AsyncMock(return_value=vector),
                                demo_verdict=AsyncMock(return_value="NO"))
                with patch("backstage.api.resolve", return_value={"kind": "transfer", "day": FESTIVAL["day"],
                                                                  "acts": ["neon-orchard", "glass-harbor"], "venues": []}):
                    async with demo_client(db, provider=provider, cap=10000, demo=True) as client:
                        response = await client.post("/api/chat", json={
                            "message": DEMO_TRANSFER, "turn_id": str(uuid4()), "revision": 0,
                        })
                self.assertEqual(response.status_code, 503)
                self.assertEqual(response.json()["sources"], [])
                provider.aembed_query.assert_awaited_once()
                db.rank.assert_not_awaited()
                provider.demo_verdict.assert_not_awaited()
                db.commit_turn.assert_not_awaited()
                self.assertEqual(sum(call.args[0] == "provider-tokens" for call in db.reserve.await_args_list), 1)

    async def test_presets_with_real_fixture_session(self):
        from test_api_postgres import SessionStore

        store = SessionStore()
        store.query = AsyncMock(return_value=[("reserved",)])
        store.snapshot = AsyncMock(return_value={**store.metadata, "model": "live"})
        store.rank = AsyncMock(side_effect=[["S01", "U03"], ["V06"], ["V04"]])
        provider = Mock(model="live", aembed_query=AsyncMock(return_value=live_vector()),
                        demo_verdict=AsyncMock(side_effect=["NO", "NO", "YES"]))
        async with demo_client(store, provider=provider, cap=10000, demo=True) as client:
            conversation = None
            for revision, question in enumerate([DEMO_TRANSFER, DEMO_BAGS, "Can I still enter Glasshouse at 20:45?"]):
                response = await client.post("/api/chat", json={
                    "message": question, "revision": revision, "conversation": conversation, "turn_id": str(uuid4()),
                })
                self.assertEqual(response.status_code, 200, response.text)
                result = response.json()
                conversation = result["conversation"]
                self.assertCountEqual([source["id"] for source in result["sources"]], DEMO_PRESETS[question][1])
                if question == DEMO_BAGS:
                    self.assertIn("Backpacks are prohibited at Glasshouse.", result["message"])
            # Last entry alone does not establish a transfer from Neon Orchard.
            response = await client.post("/api/chat", json={
                "message": DEMO_BAGS, "revision": 3, "conversation": conversation, "turn_id": str(uuid4()),
            })
            self.assertEqual(response.status_code, 400)
            self.assertEqual(provider.aembed_query.await_count, 3)
            self.assertEqual(provider.demo_verdict.await_count, 3)

    async def test_attempt_refusal_precedes_provider_budget(self):
        from test_api_postgres import SessionStore

        store = SessionStore()
        store.query = AsyncMock(return_value=[])
        store.reserve = AsyncMock(return_value=True)
        store.snapshot = AsyncMock(return_value={**store.metadata, "model": "live"})
        provider = Mock(model="live", aembed_query=AsyncMock(), demo_verdict=AsyncMock())
        async with demo_client(store, provider=provider, cap=10000, demo=True) as client:
            response = await client.post("/api/chat", json={
                "message": DEMO_TRANSFER, "revision": 0, "conversation": None, "turn_id": str(uuid4()),
            })
        self.assertEqual(response.status_code, 429)
        self.assertEqual(store.reserve.await_count, 2)
        provider.aembed_query.assert_not_awaited()
        provider.demo_verdict.assert_not_awaited()

    @unittest.skipUnless(os.environ.get("BACKSTAGE_DB_TEST") == "1", "requires isolated local pgvector")
    async def test_failed_and_concurrent_first_attempts_share_rolling_limit(self):
        db = Database(os.environ["DATABASE_URL"])
        with psycopg.connect(db.dsn) as conn:
            conn.execute((ROOT / "backstage/schema.sql").read_text())
        db.snapshot = AsyncMock(return_value={"model": "live"})
        db.reserve = AsyncMock(return_value=True)
        provider = Mock(model="live", aembed_query=AsyncMock(side_effect=TimeoutError), demo_verdict=AsyncMock())
        request = {"kind": "transfer", "acts": ["neon-orchard", "glass-harbor"],
                   "venues": [], "day": FESTIVAL["day"]}
        with patch("backstage.api.resolve", return_value=request):
            async with demo_client(db, provider=provider, cap=10000, demo=True) as client:
                async def send():
                    return await client.post("/api/chat", json={
                        "message": DEMO_TRANSFER, "revision": 0, "conversation": None, "turn_id": str(uuid4()),
                    })

                first = await send()
                self.assertEqual(first.status_code, 503)
                sid = first.cookies["__Host-backstage"]
                replies = await asyncio.gather(*(send() for _ in range(15)))
                self.assertCountEqual([reply.status_code for reply in replies], [503] * 11 + [429] * 4)
                self.assertEqual(provider.aembed_query.await_count, 12)
                self.assertEqual(sum(call.args[0] == "provider-tokens" for call in db.reserve.await_args_list), 12)
                provider.demo_verdict.assert_not_awaited()
                self.assertEqual((await db.session(sid, asyncio.get_running_loop().time() + 1))[0], 0)

    @unittest.skipUnless(os.environ.get("BACKSTAGE_DB_TEST") == "1", "requires isolated local pgvector")
    async def test_demo_pgvector_rejects_zero_before_usable_cosine_ranking(self):
        db = Database(os.environ["DATABASE_URL"])
        with psycopg.connect(db.dsn) as conn:
            conn.execute((ROOT / "backstage/schema.sql").read_text())
        raw = (ROOT / "data/sidewave.json").read_bytes()
        provider = Mock(model="synthetic-demo-vector", embed_documents=lambda texts: [live_vector() for _ in texts],
                        aembed_query=AsyncMock(side_effect=[live_vector(0.0), live_vector()]),
                        demo_verdict=AsyncMock(return_value="NO"))
        ingest(db.dsn, raw, provider)
        self.addCleanup(ingest, db.dsn, raw, OfflineEmbeddings())
        with psycopg.connect(db.dsn) as conn:
            distance = conn.execute(
                """SELECT embedding <=> %s::vector FROM records JOIN activation USING (digest) WHERE id='U03'""",
                (str(live_vector()),),
            ).fetchone()
            self.assertEqual(distance, (0.0,))
        db.rank = AsyncMock(wraps=db.rank)
        async with demo_client(db, provider=provider, cap=10000, demo=True) as client:
            async def send():
                return await client.post("/api/chat", json={
                    "message": DEMO_TRANSFER, "turn_id": str(uuid4()), "revision": 0, "conversation": None,
                })

            invalid = await send()
            self.assertEqual(invalid.status_code, 503)
            db.rank.assert_not_awaited()
            provider.demo_verdict.assert_not_awaited()
            valid = await send()
            self.assertEqual(valid.status_code, 200, valid.text)
            self.assertEqual(valid.json()["revision"], 1)
            self.assertCountEqual([row["id"] for row in valid.json()["sources"]], ["S01", "U03", "W05", "V04"])
            db.rank.assert_awaited_once()
            provider.demo_verdict.assert_awaited_once()

    async def test_follow_up_requires_destination(self):
        db = AsyncMock()
        db.reserve.return_value = True
        async with demo_client(db, provider=Mock(), cap=10000, demo=True) as client:
            response = await client.post("/api/chat", json={
                "message": DEMO_BAGS, "turn_id": str(uuid4()), "revision": 0,
            })
            self.assertEqual(response.status_code, 400)
        db.rank.assert_not_awaited()

    async def test_demo_import_timeout_does_not_change_query_or_non_demo_clients(self):
        from langchain_openai import OpenAIEmbeddings
        from openai import APITimeoutError

        requests = []
        model = "text-embedding-3-small"
        texts = [row["text"] for row in FESTIVAL["records"]]

        def respond(request):
            self.assertEqual(str(request.url), "https://synthetic.invalid/v1/embeddings")
            body = json.loads(request.content)
            self.assertEqual(body["model"], model)
            inputs = body["input"]
            requests.append((inputs, request.extensions["timeout"]["read"]))
            if inputs == ["timeout"]:
                raise ReadTimeout("simulated provider timeout", request=request)
            return Response(200, json={
                "object": "list", "model": model,
                "data": [{"object": "embedding", "index": i, "embedding": live_vector()}
                         for i in range(len(inputs))],
                "usage": {"prompt_tokens": 1, "total_tokens": 1},
            })

        with Client(transport=MockTransport(respond), trust_env=False) as sync:
            async with AsyncClient(transport=MockTransport(respond), trust_env=False) as async_client:
                def adapter(**kwargs):
                    self.assertEqual(kwargs["max_retries"], 0)
                    self.assertFalse(kwargs["check_embedding_ctx_length"])
                    return OpenAIEmbeddings(**kwargs, api_key="offline-test-only",
                                            base_url="https://synthetic.invalid/v1",
                                            http_client=sync, http_async_client=async_client)

                with (patch.dict(os.environ, {"BACKSTAGE_DEMO": "1"}, clear=True),
                      patch("langchain_openai.OpenAIEmbeddings", side_effect=adapter)):
                    provider = LangChainProvider(model)
                    self.assertEqual(await provider.aembed_query("before"), live_vector())
                    self.assertEqual(provider.embed_documents(texts), [live_vector()] * len(texts))
                    with self.assertRaises(APITimeoutError):
                        provider.embed_documents(["timeout"])
                    self.assertEqual(await provider.aembed_query("after"), live_vector())
                    os.environ.pop("BACKSTAGE_DEMO")
                    LangChainProvider(model).embed_documents(["standard"])
        self.assertEqual(requests, [
            (["before"], 1.5), (texts, 12), (["timeout"], 12), (["after"], 1.5), (["standard"], 1.5),
        ])

    def test_demo_ingestion_is_one_bounded_batch(self):
        with (patch.dict("os.environ", {"BACKSTAGE_DEMO": "1"}),
              patch("langchain_openai.OpenAIEmbeddings") as embeddings):
            provider = LangChainProvider("text-embedding-3-small")
            embeddings.return_value.embed_documents.return_value = [live_vector()]
            provider.embed_documents(["festival schedule"])
            embeddings.return_value.embed_documents.assert_called_once_with(
                ["festival schedule"], chunk_size=100,
            )
            with self.assertRaises(ValueError):
                provider.embed_documents(["record"] * 101)
            self.assertEqual(embeddings.return_value.embed_documents.call_count, 1)
            for bad in ([], [[1.0]], [live_vector(1e-60)], [live_vector(float("inf"))]):
                embeddings.return_value.embed_documents.return_value = bad
                with self.assertRaises(ValueError):
                    provider.embed_documents(["festival schedule"])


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
