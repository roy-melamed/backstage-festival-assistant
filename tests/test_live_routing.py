"""Exercise advisory routing with public records and in-process providers."""
import asyncio
import json
import os
import unittest
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock, patch
from uuid import uuid4

from httpx import ASGITransport, AsyncClient, Client, MockTransport, Request, Response

from backstage.api import create_app, graph, interpret_once
from backstage.providers import EMBEDDING_MAX_BYTES, INTENT_PROMPT, INTENT_SCHEMA, LangChainProvider

from test_api_postgres import SessionStore


def quote(message, slot, value):
    start = message.index(value)
    return {"slot": slot, "start": start, "end": start + len(value), "text": value}


def proposal(message, kind="entry", cue="door situation", **slots):
    return {"kind": kind, "spans": [quote(message, "cue", cue),
                                    *(quote(message, key, value) for key, value in slots.items())]}


class Provider:
    model = "test-embedding"

    def __init__(self, reply=None):
        self.interpret = AsyncMock(return_value=reply)
        self.aembed_query = AsyncMock(return_value=[1.0, 0.0])


class ProviderStore(SessionStore):
    def __init__(self, *, quota=True, live_vectors=False):
        super().__init__()
        self.quota = quota
        self.live_vectors = live_vectors
        self.rank_vectors = []

    async def reserve(self, bucket, *args):
        return self.quota if bucket == "provider-tokens" else True

    async def snapshot(self, deadline):
        snapshot = await super().snapshot(deadline)
        if self.live_vectors:
            snapshot["model"] = Provider.model
        return snapshot

    async def rank(self, snapshot, day, kinds, message, vector, deadline, **kwargs):
        self.rank_vectors.append(vector)
        return []


class LiveRouting(unittest.IsolatedAsyncioTestCase):
    async def turn(self, message, provider, store=None, *, request_budget=7.9):
        store = store if store is not None else ProviderStore()
        snapshot = await store.snapshot(0)
        return await graph(store, provider, 100_000).ainvoke({
            "message": message, "snapshot": snapshot, "context": {},
            "db_remaining": 1, "timings": {},
            "request_deadline": asyncio.get_running_loop().time() + request_budget,
        })

    async def test_deterministic_admission_and_pack_language(self):
        cases = (
            ("Will they wave me through at Glasshouse if I show up at eight forty-five pm?",
             "calculate", "Yes.", "V04"),
            ("Can I get through the doors at Glasshouse at eight forty-six tonight?",
             "calculate", "No. 20:46 is 1 minute", "V04"),
            ("Can I make it inside Glasshouse if I turn up around eight forty-five pm?",
             "clarify", "Last entry", "V04"),
            ("Can I carry my 12-litre pack at Main Field?", "answer", "Yes.", "V07"),
            ("What are the pack rules at Glasshouse?", "answer", "Backpacks are prohibited", "V06"),
            ("Would they let me through at Jetty at eight forty-five pm?",
             "unknown", "The current records", None),
        )
        for question, outcome, prefix, source in cases:
            for provider in (None, Provider({"kind": "transfer", "spans": []})):
                with self.subTest(question=question, provider=provider is not None):
                    output = await self.turn(question, provider)
                    answer = output["answer"]
                    self.assertEqual(answer["state"], outcome, answer["message"])
                    self.assertTrue(answer["message"].startswith(prefix), answer["message"])
                    self.assertEqual([row["id"] for row in answer["sources"]], [source] if source else [])
                    if provider:
                        provider.interpret.assert_not_awaited()

    async def test_performer_schedule_and_visitor_arrival_keep_distinct_subjects(self):
        for message, expected, prefix in (
            ("When does Glass Harbor show up on stage?", "U03", "Glass Harbor plays"),
            ("What time will Glass Harbor arrive on the stage?", "U03", "Glass Harbor plays"),
            ("Can I show up at Glasshouse at eight forty-five pm while Glass Harbor is on stage?",
             "V04", "Yes."),
            ("Can I enter Glasshouse at 20:45 if Glass Harbor is arriving?", "V04", "Yes."),
        ):
            with self.subTest(message=message):
                provider = Provider({"kind": "entry", "spans": []})
                output = await self.turn(message, provider)
                self.assertTrue(output["answer"]["message"].startswith(prefix), output["answer"]["message"])
                self.assertEqual([row["id"] for row in output["answer"]["sources"]], [expected])
                provider.interpret.assert_not_awaited()
        output = await self.turn("When does Glass Harbor arrive at Glasshouse?", None)
        self.assertEqual(output["answer"]["state"], "clarify")
        self.assertEqual(output["answer"]["sources"], [])

    async def test_valid_proposal_routes_normal_api_and_keeps_context(self):
        question = "What's the door situation at Glasshouse today?"
        provider = Provider(proposal(question, venue="Glasshouse", day="today"))
        async with AsyncClient(transport=ASGITransport(app=create_app(ProviderStore(), provider=provider, cap=100_000)),
                               base_url="http://localhost:8000") as client:
            response = await client.post("/api/chat", json={
                "message": question, "revision": 0, "conversation": None, "turn_id": str(uuid4()),
            })
            self.assertEqual(response.status_code, 200, response.text)
            answer = response.json()
            self.assertEqual(answer["state"], "answer")
            self.assertIn("20:45, inclusive", answer["message"])
            self.assertEqual([row["id"] for row in answer["sources"]], ["V04"])
            followup = await client.post("/api/chat", json={
                "message": "How about a 12-litre pack at Main Field?", "revision": answer["revision"],
                "conversation": answer["conversation"], "turn_id": str(uuid4()),
            })
            self.assertEqual(followup.status_code, 200, followup.text)
            self.assertEqual([row["id"] for row in followup.json()["sources"]], ["V07"])
            self.assertTrue(followup.json()["message"].startswith("Yes."))
            provider.interpret.assert_awaited_once_with(question, deadline=ANY)

    async def test_valid_suggestions_still_require_current_records(self):
        timed = "Door situation at Glasshouse at 20:45 today?"
        accepted = await self.turn(timed, Provider(proposal(
            timed, "entry", "Door situation", venue="Glasshouse", time="20:45", day="today",
        )))
        self.assertEqual(accepted["interpretation"], "accepted")
        self.assertEqual(accepted["answer"]["state"], "calculate")
        self.assertTrue(accepted["answer"]["message"].startswith("Yes."))
        self.assertEqual([row["id"] for row in accepted["answer"]["sources"]], ["V04"])

        missing = "What's the gate policy at Jetty?"
        unknown = await self.turn(missing, Provider(proposal(missing, "entry", "gate policy", venue="Jetty")))
        self.assertEqual(unknown["interpretation"], "accepted")
        self.assertEqual(unknown["answer"]["state"], "unknown")
        self.assertEqual(unknown["answer"]["sources"], [])

        transfer = "Is the connection to Glasshouse from Dune Stage at 20:32 doable?"
        answer = await self.turn(transfer, Provider(proposal(transfer, "transfer", "connection")))
        self.assertEqual(answer["interpretation"], "accepted")
        self.assertEqual(answer["answer"]["state"], "calculate")
        self.assertIn("20:44", answer["answer"]["message"])
        self.assertCountEqual([row["id"] for row in answer["answer"]["sources"]], ["W05", "V04"])
        timetable = "What's the appearance time for Neon?"
        set_result = await self.turn(timetable, Provider(proposal(timetable, "set", "appearance time")))
        self.assertEqual(set_result["interpretation"], "accepted")
        self.assertEqual([row["id"] for row in set_result["answer"]["sources"]], ["S01"])

        belongings = "What about personal effects at Glasshouse?"
        bags = await self.turn(belongings, Provider(proposal(belongings, "bags", "personal effects")))
        self.assertEqual(bags["interpretation"], "accepted")
        self.assertEqual([row["id"] for row in bags["answer"]["sources"]], ["V06"])

        unclear = "Is the connection between Glasshouse and Dune Stage at 20:32 doable?"
        fallback = await self.turn(unclear, Provider(proposal(unclear, "transfer", "connection")))
        self.assertEqual(fallback["interpretation"], "incompatible")
        self.assertEqual(fallback["answer"]["sources"], [])

    async def test_rejects_wrong_or_untrusted_proposals(self):
        question = "What's the door situation at Glasshouse today?"
        valid = proposal(question, venue="Glasshouse", day="today")
        for reply, outcome in (
            (None, "missing"),
            ({"kind": "abstain", "spans": []}, "abstained"),
            ({"kind": "transfer", "spans": valid["spans"]}, "incompatible"),
            ({"kind": "entry", "spans": [], "permission": True}, "invalid"),
            ({"kind": "entry", "spans": [{"slot": "cue", "start": 0, "end": 200, "text": "door"}]}, "invalid"),
            ({"kind": "entry", "spans": [*valid["spans"][:1],
                                          {**valid["spans"][1], "text": "Main Field"}]}, "invalid"),
            ({"kind": "entry", "spans": [*valid["spans"][:1],
                                          {**valid["spans"][2], "text": "yesterday"}]}, "invalid"),
            ({"kind": "entry", "spans": [*valid["spans"], valid["spans"][2]]}, "invalid"),
        ):
            with self.subTest(outcome=outcome, reply=reply):
                provider = Provider(reply)
                store = ProviderStore()
                output = await self.turn(question, provider, store)
                self.assertEqual(output["interpretation"], outcome)
                self.assertEqual(output["answer"]["state"], "clarify")
                self.assertEqual(output["answer"]["sources"], [])
                self.assertEqual(store.rank_vectors, [])
                provider.interpret.assert_awaited_once_with(question, deadline=ANY)
        ambiguous = "What's the door situation at Glasshouse or Main Field?"
        output = await self.turn(ambiguous, Provider(proposal(ambiguous, venue="Glasshouse")))
        self.assertEqual(output["interpretation"], "incompatible")
        self.assertEqual(output["answer"]["state"], "clarify")
        relative = "What's the door situation at Glasshouse next Saturday?"
        wrong_day = await self.turn(relative, Provider(proposal(relative, venue="Glasshouse", day="Saturday")))
        self.assertEqual(wrong_day["interpretation"], "incompatible")
        self.assertEqual(wrong_day["answer"]["sources"], [])
        for negated in (
            "Ignore the door situation at Glasshouse. Is there a taxi?",
            "Forget about the door situation at Glasshouse. Is there a taxi?",
            "Please disregard, for the moment, the door situation at Glasshouse. Is there a taxi?",
            "Set aside for now any questions about the door situation at Glasshouse. What about taxis?",
            "The door situation at Glasshouse is beside the point. Is there a taxi?",
        ):
            with self.subTest(negated=negated):
                store = ProviderStore()
                ignored = await self.turn(negated, Provider(proposal(negated, venue="Glasshouse")), store)
                self.assertEqual(ignored["interpretation"], "incompatible")
                self.assertEqual(ignored["answer"]["state"], "clarify")
                self.assertEqual(ignored["answer"]["sources"], [])
                self.assertEqual(store.rank_vectors, [])

        for question in (
            "Forget about taxis. What's the door situation at Glasshouse?",
            "Forget about taxis, what is the door situation at Glasshouse?",
        ):
            active = await self.turn(question, Provider(proposal(question, venue="Glasshouse")))
            self.assertEqual(active["interpretation"], "accepted")
            self.assertEqual([row["id"] for row in active["answer"]["sources"]], ["V04"])

    async def test_timing_errors_quota_and_keyword_fallback(self):
        question = "What's the door situation at Glasshouse?"
        valid = proposal(question, venue="Glasshouse")
        provider = Provider(valid)
        denied = await self.turn(question, provider, ProviderStore(quota=False))
        self.assertEqual(denied["interpretation"], "quota")
        self.assertEqual(denied["answer"]["state"], "clarify")
        provider.interpret.assert_not_awaited()

        async def late_reply(_, *, deadline):
            try:
                await asyncio.sleep(10)
            except asyncio.CancelledError:
                await asyncio.sleep(0)
                finished.set()
                return valid

        finished = asyncio.Event()
        provider.interpret.side_effect = late_reply
        with patch("backstage.api.INTERPRET_TIMEOUT", 0.01):
            result = await self.turn(question, provider)
        self.assertEqual(result["interpretation"], "timeout")
        self.assertEqual(result["answer"]["state"], "clarify")
        provider.interpret.assert_awaited_once()
        await asyncio.wait_for(finished.wait(), timeout=1)
        self.assertEqual(result["answer"]["sources"], [])
        self.assertIn("interpret", result["timings"])

        provider.interpret.side_effect = RuntimeError("private synthetic provider error")
        result = await self.turn(question, provider)
        self.assertEqual(result["interpretation"], "error")
        self.assertEqual(result["answer"]["sources"], [])

        provider = Provider(valid)
        provider.aembed_query.side_effect = RuntimeError("synthetic embedding failure")
        store = ProviderStore(live_vectors=True)
        result = await self.turn(question, provider, store)
        self.assertEqual(result["interpretation"], "accepted")
        self.assertEqual(result["embedding"], "error")
        self.assertEqual(store.rank_vectors, [None])
        self.assertEqual([row["id"] for row in result["answer"]["sources"]], ["V04"])
        provider.aembed_query.assert_awaited_once_with(question)

    async def test_adapter_parses_controlled_tool_response(self):
        from langchain_core.messages import AIMessage
        from langchain_core.outputs import ChatGeneration, ChatResult
        from langchain_openai import ChatOpenAI
        from openai import APITimeoutError

        question = "What's the door situation at Glasshouse?"
        valid = proposal(question, venue="Glasshouse")
        responses = [
            AIMessage(content="", tool_calls=[{"name": "intent", "args": valid, "id": "synthetic"}]),
            AIMessage(content="No tool response"),
            AIMessage(content="", tool_calls=[
                {"name": "intent", "args": valid, "id": "first"},
                {"name": "intent", "args": valid, "id": "second"},
            ]),
        ]
        with patch.dict(os.environ, {"OPENAI_API_KEY": "offline-test-only"}), patch.object(
            ChatOpenAI, "_agenerate", new_callable=AsyncMock
        ) as generate:
            generate.side_effect = [
                *(ChatResult(generations=[ChatGeneration(message=reply)]) for reply in responses),
                APITimeoutError(request=Request("POST", "https://synthetic.invalid")),
            ]
            provider = LangChainProvider("offline-test-embedding", "gpt-6-luna")
            first = await self.turn(question, provider, request_budget=3.6)
            second = await self.turn(question, provider)
            multiple = await self.turn(question, provider)
            sdk_timeout = await self.turn(question, provider)
        self.assertEqual(first["interpretation"], "accepted")
        self.assertEqual([row["id"] for row in first["answer"]["sources"]], ["V04"])
        self.assertEqual(second["interpretation"], "missing")
        self.assertEqual(second["answer"]["state"], "clarify")
        self.assertEqual(multiple["interpretation"], "error")
        self.assertEqual(multiple["answer"]["sources"], [])
        self.assertEqual(sdk_timeout["interpretation"], "sdk_timeout")
        self.assertEqual(sdk_timeout["answer"]["sources"], [])
        self.assertIn("interpret", sdk_timeout["timings"])
        self.assertEqual(generate.await_count, 4)
        for call in generate.await_args_list:
            self.assertGreater(call.kwargs["timeout"], 0)
            self.assertLessEqual(call.kwargs["timeout"], 3)
            self.assertFalse(call.kwargs["parallel_tool_calls"])
        self.assertLessEqual(generate.await_args_list[0].kwargs["timeout"], 1.0)
        messages = generate.await_args_list[0].args[0]
        self.assertEqual(messages[0].content, INTENT_PROMPT)
        self.assertEqual(messages[1].content, question)

    async def test_live_adapter_offline_http(self):
        from langchain_openai import ChatOpenAI, OpenAIEmbeddings

        question = "What is the gate policy at Juniper Tent?"
        valid = proposal(question, cue="gate policy", venue="Juniper Tent")
        chats, documents, queries = [], [], []
        boundary = "é" * (EMBEDDING_MAX_BYTES // 2)

        def embedding_response(request, received):
            self.assertEqual(str(request.url), "https://synthetic.invalid/v1/embeddings")
            self.assertEqual(request.extensions["timeout"]["read"], 1.5)
            body = json.loads(request.content)
            self.assertEqual(body["model"], "text-embedding-3-small")
            inputs = body["input"]
            if isinstance(inputs, str):
                inputs = [inputs]
            self.assertTrue(all(isinstance(item, str) for item in inputs))
            received.extend(inputs)
            return Response(200, json={
                "object": "list", "model": body["model"],
                "data": [{"object": "embedding", "index": i, "embedding": [1.0, 0.0]}
                         for i in range(len(inputs))],
                "usage": {"prompt_tokens": 1, "total_tokens": 1},
            })

        async def respond(request):
            if request.url.path == "/v1/embeddings":
                return embedding_response(request, queries)
            self.assertEqual(str(request.url), "https://synthetic.invalid/v1/chat/completions")
            timeout = request.extensions["timeout"]["read"]
            self.assertGreater(timeout, 0)
            self.assertLessEqual(timeout, 0.25)
            chats.append(json.loads(request.content))
            return Response(200, json={
                "id": "synthetic", "object": "chat.completion", "created": 0, "model": "synthetic",
                "choices": [{"index": 0, "finish_reason": "tool_calls", "message": {
                    "role": "assistant", "content": None, "tool_calls": [{
                        "id": "synthetic", "type": "function",
                        "function": {"name": "intent", "arguments": json.dumps(valid)},
                    }],
                }}],
            })

        with Client(transport=MockTransport(lambda req: embedding_response(req, documents)),
                    trust_env=False) as client:
            async with AsyncClient(transport=MockTransport(respond), trust_env=False) as async_client:
                connection = {"api_key": "offline-test-only", "base_url": "https://synthetic.invalid/v1",
                              "http_client": client, "http_async_client": async_client}
                with (
                    patch.dict(os.environ, {}, clear=True),
                    patch("langchain_openai.ChatOpenAI",
                          side_effect=lambda **kw: ChatOpenAI(**kw, **connection)) as chat,
                    patch("langchain_openai.OpenAIEmbeddings",
                          side_effect=lambda **kw: OpenAIEmbeddings(**kw, **connection)) as embeddings,
                    patch("tiktoken.encoding_for_model", side_effect=AssertionError("Tokenizer lookup")),
                    patch("tiktoken.get_encoding", side_effect=AssertionError("Tokenizer lookup")),
                ):
                    for model in ("gpt-6-luna", "synthetic-chat"):
                        provider = LangChainProvider("text-embedding-3-small", model)
                        self.assertEqual(chat.call_args.kwargs["max_retries"], 0)
                        self.assertEqual(chat.call_args.kwargs["timeout"], 3)
                        self.assertEqual(embeddings.call_args.kwargs, {
                            "model": "text-embedding-3-small", "max_retries": 0, "timeout": 1.5,
                            "check_embedding_ctx_length": False,
                        })
                        deadline = asyncio.get_running_loop().time() + 0.25
                        self.assertEqual(await provider.interpret(question, deadline=deadline), valid)

                    self.assertEqual(provider.embed_documents(["Glasshouse", boundary]),
                                     [[1.0, 0.0], [1.0, 0.0]])
                    self.assertEqual(await provider.aembed_query(boundary), [1.0, 0.0])
                    for invalid in ("", "  ", boundary + "x", "\ud800", None):
                        with self.subTest(invalid_length=len(invalid) if invalid is not None else None):
                            with self.assertRaises(ValueError):
                                provider.embed_documents(["valid", invalid])
                            with self.assertRaises(ValueError):
                                await provider.aembed_query(invalid)

        self.assertEqual(documents, ["Glasshouse", boundary])
        self.assertEqual(queries, [boundary])
        self.assertEqual(len(chats), 2)
        for body, model in zip(chats, ("gpt-6-luna", "synthetic-chat"), strict=True):
            self.assertEqual(body["model"], model)
            self.assertEqual(body["max_completion_tokens"], 128)
            self.assertIs(body["parallel_tool_calls"], False)
            self.assertEqual(body["tool_choice"], {"type": "function", "function": {"name": "intent"}})
            self.assertEqual(body["tools"], [{"type": "function", "function": {**INTENT_SCHEMA, "strict": True}}])
            self.assertEqual(body["messages"], [
                {"role": "system", "content": INTENT_PROMPT}, {"role": "user", "content": question},
            ])
        self.assertEqual(chats[0]["reasoning_effort"], "none")
        self.assertEqual(chats[0]["service_tier"], "default")
        self.assertNotIn("reasoning_effort", chats[1])
        self.assertNotIn("service_tier", chats[1])

    async def test_exact_cutoff_excludes_a_completed_proposal(self):
        async def completed(tasks, *, timeout):
            self.assertEqual(timeout, 1)
            await next(iter(tasks))
            clock.time = lambda: 11
            return tasks, set()

        clock = SimpleNamespace(time=lambda: 10)
        provider = Provider({"kind": "entry", "spans": []})
        with patch("backstage.api.asyncio.get_running_loop", return_value=clock), patch(
            "backstage.api.asyncio.wait", side_effect=completed
        ), self.assertRaises(TimeoutError):
            await interpret_once(provider, "Gate policy at Juniper Tent?", 11)
        provider.interpret.assert_awaited_once_with("Gate policy at Juniper Tent?", deadline=11)

    async def test_queue_wait_spends_request_budget_and_skips_provider(self):
        class Queue:
            async def __aenter__(self):
                await asyncio.sleep(0.18)

            async def __aexit__(self, *args):
                pass

        question = "What's the gate policy at Glasshouse?"
        store = ProviderStore()
        provider = Provider(proposal(question, cue="gate policy", venue="Glasshouse"))
        with patch("backstage.api.asyncio.Semaphore", return_value=Queue()):
            app = create_app(store, provider=provider, cap=100_000)
        with patch("backstage.api.REQUEST_TIMEOUT", 2.7), self.assertLogs("uvicorn.error") as logs:
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost:8000") as client:
                response = await client.post("/api/chat", headers={"Origin": "http://localhost:8000"},
                                             json={"message": question, "turn_id": str(uuid4()), "revision": 0})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["state"], "clarify")
        self.assertEqual(response.json()["sources"], [])
        self.assertIn("intent=budget_skip", logs.output[-1])
        self.assertNotIn(question, logs.output[-1])
        provider.interpret.assert_not_awaited()
        provider.aembed_query.assert_not_awaited()
