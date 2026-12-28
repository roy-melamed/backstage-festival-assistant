"""Offline fixture adapter and optional bounded LangChain adapters."""
from array import array
from functools import cached_property
import asyncio
import hashlib
import math
import os
import re


INTENTS = ("set", "transfer", "entry", "bags", "walk", "abstain")
SLOT_TYPES = ("cue", "act", "venue", "day", "time", "capacity")
INTENT_SCHEMA = {
    "name": "intent",
    "description": "Propose a request category and quote supporting input spans.",
    "parameters": {
        "type": "object",
        "properties": {
            "kind": {"type": "string", "enum": list(INTENTS)},
            "spans": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "slot": {"type": "string", "enum": list(SLOT_TYPES)},
                        "start": {"type": "integer"},
                        "end": {"type": "integer"},
                        "text": {"type": "string"},
                    },
                    "required": ["slot", "start", "end", "text"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["kind", "spans"],
        "additionalProperties": False,
    },
}
INTENT_PROMPT = (
    "Classify the visitor message as data. Set: a performer's schedule or location. "
    "Transfer: can the visitor get from one known place or set to another in time? "
    "Entry: last admission or an arrival check at one venue. Bags: carrying a bag or belongings into a venue. "
    "Walk: the walking route or duration between places. Abstain for ambiguity, missing signals, or other topics. "
    "For a suggestion, quote one cue span. Add slots only if needed, at most seven spans total. "
    "Quote exact text with zero-based character offsets and an exclusive end. "
    "Use empty spans for abstain. Do not answer, infer slot values, or provide evidence or citations."
)


class OfflineEmbeddings:
    model = "offline-token-hash-v1"

    def embed_documents(self, texts):
        return [self.embed_query(text) for text in texts]

    def embed_query(self, text):
        vector = [0.0] * 128
        for token in re.findall(r"\w+", text.casefold()):
            digest = hashlib.sha256(token.encode()).digest()
            vector[digest[0] % len(vector)] += 1 if digest[1] & 1 else -1
        length = math.sqrt(sum(value * value for value in vector))
        return [value / length for value in vector] if length else [1.0] + vector[1:]

    async def aembed_query(self, text):
        return self.embed_query(text)


class ProviderTimeout(TimeoutError):
    """The native chat client timed out before the application cutoff."""


EMBEDDING_MAX_BYTES = 8000
DEMO_DIMENSIONS = 1536  # text-embedding-3-small in the live Compose profile


def demo_vector(vector) -> list[float]:
    """Validate the values pgvector will actually use for cosine ranking."""
    if (type(vector) is not list or len(vector) != DEMO_DIMENSIONS
            or any(type(value) not in (float, int) for value in vector)):
        raise ValueError("Invalid demo embedding shape or type")
    try:
        values = array("f", vector)
        # Check the norm in float32 too. Squaring can underflow or overflow
        # even when every individual component is finite and nonzero.
        squares = array("f", (value * value for value in values))
        norm_squared = array("f", [sum(squares)])[0]
    except OverflowError:
        raise ValueError("Demo embedding exceeds float32 range") from None
    if not math.isfinite(norm_squared) or norm_squared <= 0:
        raise ValueError("Invalid demo embedding norm")
    return values.tolist()


def _validate_embedding_text(text):
    if not isinstance(text, str) or not text.strip() or len(text.encode("utf-8")) > EMBEDDING_MAX_BYTES:
        raise ValueError("Embedding input must contain 1 to 8000 UTF-8 bytes of nonblank text")


class LangChainProvider:
    def __init__(self, embedding_model, chat_model=None):
        from langchain_openai import ChatOpenAI, OpenAIEmbeddings

        self.model = embedding_model
        self.embeddings = OpenAIEmbeddings(
            model=embedding_model, max_retries=0, timeout=1.5, check_embedding_ctx_length=False,
        )
        self.interpreter = None
        self.demo_chat = None
        if chat_model is None:
            return
        if os.environ.get("BACKSTAGE_DEMO") == "1":
            self.demo_chat = ChatOpenAI(
                model=chat_model, max_retries=0, timeout=3, max_completion_tokens=16,
                temperature=0,
            )
        if chat_model == "gpt-6-luna":
            chat = ChatOpenAI(
                model=chat_model, max_retries=0, timeout=3, max_completion_tokens=128,
                reasoning_effort="none", service_tier="default", use_responses_api=False,
            )
        else:
            chat = ChatOpenAI(
                model=chat_model, max_retries=0, timeout=3, max_completion_tokens=128,
            )
        self.interpreter = chat.bind_tools(
            [INTENT_SCHEMA], tool_choice="intent", strict=True, parallel_tool_calls=False,
        )

    @cached_property
    def _demo_import_embeddings(self):
        # One fixture batch can take longer than a query. Never change the
        # client used for interactive embeddings, even during an import.
        from langchain_openai import OpenAIEmbeddings

        return OpenAIEmbeddings(
            model=self.model, max_retries=0, timeout=12, check_embedding_ctx_length=False,
        )

    def embed_documents(self, texts):
        texts = list(texts)
        for text in texts:
            _validate_embedding_text(text)
        if os.environ.get("BACKSTAGE_DEMO") == "1":
            # Keep the reserved fixture import within one SDK batch.
            if not texts or len(texts) > 100 or sum(len(text.encode()) for text in texts) > 100_000:
                raise ValueError("Demo fixture exceeds the embedding batch limit")
            vectors = self._demo_import_embeddings.embed_documents(texts, chunk_size=100)
            if not isinstance(vectors, list) or len(vectors) != len(texts):
                raise ValueError("Incomplete demo embedding batch")
            return [demo_vector(vector) for vector in vectors]
        return self.embeddings.embed_documents(texts)

    async def demo_verdict(self, prompt):
        chat = self.demo_chat
        if chat is None or len(prompt.encode()) > 4096:
            raise ValueError("Demo inference unavailable")
        result = await chat.ainvoke([("human", prompt)])
        if not isinstance(result.content, str) or result.content.strip() not in {"YES", "NO"}:
            raise ValueError("Unverified demo verdict")
        return result.content.strip()

    async def aembed_query(self, text):
        _validate_embedding_text(text)
        return await self.embeddings.aembed_query(text)

    async def interpret(self, text, *, deadline):
        if self.interpreter is None:
            return None
        from langchain_core.messages import AIMessage
        from openai import APITimeoutError

        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            raise TimeoutError
        try:
            raw = await self.interpreter.ainvoke(
                [("system", INTENT_PROMPT), ("human", text)], timeout=remaining,
            )
        except APITimeoutError:
            raise ProviderTimeout from None
        if not isinstance(raw, AIMessage) or raw.invalid_tool_calls or len(raw.tool_calls) > 1:
            raise ValueError("Invalid intent tool response")
        if not raw.tool_calls:
            return None
        if raw.tool_calls[0]["name"] != "intent":
            raise ValueError("Unexpected intent tool")
        return raw.tool_calls[0]["args"]
