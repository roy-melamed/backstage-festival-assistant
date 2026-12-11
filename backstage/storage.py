"""Parameterized PostgreSQL lookups over one pinned immutable snapshot."""
import asyncio
import hashlib
import math
import os
from pathlib import Path
from typing import TypedDict

import psycopg
from psycopg.types.json import Jsonb

from .corpus import instant, prepare


CURRENT = """
r.digest = %(digest)s AND r.day = %(day)s AND r.published <= %(as_of)s
AND NOT EXISTS (
    SELECT 1 FROM records replacement
    WHERE replacement.digest = r.digest AND replacement.day = r.day
      AND replacement.supersedes = r.id AND replacement.published <= %(as_of)s
)
"""
FILTER = """
 AND r.kind = ANY(%(kinds)s)
 AND (%(acts)s::text[] IS NULL OR r.act = ANY(%(acts)s))
 AND (%(venue)s::text IS NULL OR r.venue = %(venue)s)
 AND (%(origin)s::text IS NULL OR r.origin = %(origin)s)
"""
ACTIVE = """
SELECT s.metadata, s.model, s.digest FROM activation a JOIN snapshots s ON s.digest = a.digest
WHERE s.record_count = (SELECT count(*) FROM records r WHERE r.digest = s.digest)
AND to_regclass('sessions') IS NOT NULL AND to_regclass('turn_receipts') IS NOT NULL
AND to_regclass('quotas') IS NOT NULL
"""

RESERVE = """
INSERT INTO quotas VALUES (%s, (now() AT TIME ZONE 'UTC')::date, %s)
ON CONFLICT (bucket, period) DO UPDATE SET used = quotas.used + EXCLUDED.used
WHERE quotas.used + EXCLUDED.used <= %s RETURNING used
"""


def fuse(*lists):
    scores: dict[str, float] = {}
    for ranked in lists:
        for rank, key in enumerate(ranked, 1):
            scores[key] = scores.get(key, 0) + 1 / (60 + rank)
    return sorted(scores, key=lambda key: (-scores[key], key))


class SessionContext(TypedDict, total=False):
    day: str
    act: str
    occurrence: str
    venue: str
    pending: list[str]
    pending_detail: str
    bag_topic: str
    _rate: list[float]


class Database:
    def __init__(self, dsn):
        self.dsn = dsn

    async def query(self, sql, params=None, *, deadline):
        remaining = deadline - asyncio.get_running_loop().time()
        async with asyncio.timeout(max(0, remaining)):
            async with await psycopg.AsyncConnection.connect(self.dsn) as conn:
                remaining = max(1, int((deadline - asyncio.get_running_loop().time()) * 1000))
                await conn.execute("SELECT set_config('statement_timeout', %s, true)", (str(remaining),))
                cursor = await conn.execute(sql, params)
                return await cursor.fetchall()

    async def snapshot(self, deadline):
        rows = await self.query(ACTIVE, deadline=deadline)
        if not rows:
            raise LookupError("No complete snapshot")
        return {**rows[0][0], "model": rows[0][1], "storage_key": rows[0][2]}

    async def exact(self, snapshot, day, kind, deadline, *, acts=None, venue=None, origin=None):
        params = {**snapshot, "digest": snapshot["storage_key"], "day": day, "kinds": [kind], "acts": acts,
                  "venue": venue, "origin": origin}
        rows = await self.query(
            "SELECT r.facts FROM records r WHERE " + CURRENT + FILTER + " ORDER BY r.id LIMIT 21",
            params, deadline=deadline,
        )
        return [row[0] for row in rows]

    async def rank(self, snapshot, day, kinds, text, vector, deadline, *, acts=None, venue=None):
        params = {**snapshot, "digest": snapshot["storage_key"], "day": day, "kinds": kinds, "acts": acts, "venue": venue,
                  "origin": None, "query": text, "vector": str(vector)}
        base = "SELECT r.id FROM records r WHERE " + CURRENT + FILTER
        query = "replace(plainto_tsquery('english', %(query)s)::text, ' & ', ' | ')::tsquery"
        keyword = await self.query(
            base + f" AND r.search @@ {query} ORDER BY ts_rank(r.search, {query}) DESC, r.id LIMIT 20",
            params, deadline=deadline,
        )
        semantic = []
        if vector is not None:
            semantic = await self.query(
                base + " ORDER BY r.embedding <=> %(vector)s::vector, r.id LIMIT 20",
                params, deadline=deadline,
            )
        return fuse([row[0] for row in keyword], [row[0] for row in semantic])

    async def history(self, snapshot, row, deadline):
        if not row.get("supersedes"):
            return []
        rows = await self.query(
            """WITH RECURSIVE history AS (
                SELECT id, supersedes, facts, 1 AS depth FROM records WHERE digest = %s AND id = %s
                UNION ALL
                SELECT r.id, r.supersedes, r.facts, h.depth + 1 FROM records r
                JOIN history h ON r.id = h.supersedes WHERE r.digest = %s AND h.depth < 20
            ) SELECT facts FROM history ORDER BY depth""",
            (snapshot["storage_key"], row["supersedes"], snapshot["storage_key"]), deadline=deadline,
        )
        return [item[0] for item in rows]

    async def reserve(self, bucket, amount, cap, deadline):
        if amount > cap:
            return False
        rows = await self.query(
            RESERVE, (bucket, amount, cap), deadline=deadline,
        )
        return bool(rows)

    async def session(self, session_id, deadline) -> tuple[int, SessionContext] | None:
        rows = await self.query(
            "SELECT revision, context FROM sessions WHERE id = %s AND expires > now()",
            (session_id,), deadline=deadline,
        )
        return rows[0] if rows else None

    async def new_session(self, session_id, deadline):
        await self.query(
            """WITH expired AS (DELETE FROM sessions WHERE expires <= now())
            INSERT INTO sessions (id, expires) VALUES (%s, now() + interval '30 minutes') RETURNING id""",
            (session_id,), deadline=deadline,
        )

    async def commit_turn(self, sid, revision, turn_id, context, rate, deadline):
        try:
            rows = await self.query(
                """WITH updated AS (
                    UPDATE sessions SET revision = sessions.revision + 1, context = %s,
                        expires = now() + interval '30 minutes'
                    WHERE id = %s AND revision = %s AND expires > now()
                    AND NOT EXISTS (SELECT 1 FROM turn_receipts WHERE session_id = %s AND turn_id = %s)
                    RETURNING id
                )
                INSERT INTO turn_receipts SELECT id, %s FROM updated
                RETURNING turn_id""",
                (Jsonb({**context, "_rate": rate}), sid, revision, sid, turn_id, turn_id),
                deadline=deadline,
            )
        except psycopg.errors.UniqueViolation:
            return False
        return bool(rows)


def ingest(dsn, raw, embeddings, *, provider_cap=None):
    """Commit records and pointer in one transaction, preserving the prior snapshot."""
    metadata, records = prepare(raw)
    storage_key = hashlib.sha256(f'{metadata["digest"]}:{embeddings.model}'.encode()).hexdigest()
    with psycopg.connect(dsn) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(763324)")
        existing = conn.execute(
            """SELECT model FROM snapshots s WHERE digest = %s
            AND record_count = (SELECT count(*) FROM records WHERE digest = s.digest)""",
            (storage_key,),
        ).fetchone()
        if existing and existing[0] != embeddings.model:
            raise ValueError("Snapshot already uses a different embedding version")
        if not existing:
            texts = [row["text"] for row in records]
            if provider_cap is not None:
                amount = sum(len(text.encode()) + 64 for text in texts)
                if amount > provider_cap:
                    raise ValueError("Insufficient provider budget for ingestion")
                with psycopg.connect(dsn) as quota:
                    receipt = quota.execute(RESERVE, ("provider-tokens", amount, provider_cap)).fetchone()
                    if receipt is None:
                        raise ValueError("Insufficient provider budget for ingestion")
            vectors = embeddings.embed_documents(texts)
            if (len(vectors) != len(records) or not vectors[0]
                    or any(len(vector) != len(vectors[0]) or not any(vector)
                           or not all(math.isfinite(value) for value in vector) for vector in vectors)):
                raise ValueError("Invalid snapshot embeddings")
            conn.execute("INSERT INTO snapshots VALUES (%s, %s, %s, %s)",
                         (storage_key, Jsonb(metadata), embeddings.model, len(records)))
            with conn.cursor() as cursor:
                cursor.executemany(
                    """INSERT INTO records (digest,id,day,published,supersedes,kind,act,venue,origin,facts,embedding)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::vector)""",
                    [(storage_key, row["id"], row["day"], instant(row["published_at"]),
                      row.get("supersedes"), row["kind"], row.get("act_id"), row["venue_id"],
                      row.get("origin_id"), Jsonb(row), str(vector))
                     for row, vector in zip(records, vectors, strict=True)],
                )
        conn.execute(
            """INSERT INTO activation (digest) VALUES (%s) ON CONFLICT (singleton)
            DO UPDATE SET digest = EXCLUDED.digest, previous = activation.digest
            WHERE activation.digest != EXCLUDED.digest""",
            (storage_key,),
        )
    return metadata["digest"]


def command():
    import argparse
    from .providers import LangChainProvider, OfflineEmbeddings

    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["migrate", "ingest", "rollback"])
    parser.add_argument("fixture", nargs="?", default="data/sidewave.json")
    parser.add_argument("--live-embeddings", action="store_true")
    args = parser.parse_args()
    dsn = os.environ["DATABASE_URL"]
    if args.action == "ingest":
        raw = Path(args.fixture).read_bytes()
        if args.live_embeddings:
            cap = int(os.environ.get("DAILY_PROVIDER_TOKEN_CAP", "0"))
            if os.environ.get("LIVE_PROVIDER_ENABLED") != "1" or cap <= 0:
                parser.exit(1, "Live embeddings are disabled\n")
            embedding = LangChainProvider(os.environ["EMBEDDING_MODEL"])
            try:
                print(ingest(dsn, raw, embedding, provider_cap=cap))
            except Exception:
                parser.exit(1, "Live snapshot import failed\n")
        else:
            print(ingest(dsn, raw, OfflineEmbeddings()))
        return
    with psycopg.connect(dsn) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(763324)")
        if args.action == "migrate":
            conn.execute(Path(__file__).with_name("schema.sql").read_text())
        else:
            changed = conn.execute(
                "UPDATE activation SET digest = previous, previous = digest WHERE previous IS NOT NULL"
            )
            if changed.rowcount != 1:
                parser.exit(1, "No previous snapshot\n")


if __name__ == "__main__":
    command()
