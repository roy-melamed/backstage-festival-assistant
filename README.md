# Backstage

**Can I stay until the end of this set and still catch the next one?**

Backstage is a festival concierge for Sidewave, a fictional one-day music festival. It combines published set times, schedule amendments, walking times, and venue rules in a chat with a timeline and expandable sources. This portfolio project includes a working local demo built around the [Sidewave snapshot](data/sidewave.json).

## Run the local demo

From the repository root, with Docker running and Docker Compose v2 available, run:

```sh
docker compose up --build -d
docker compose ps -a
curl --fail --show-error http://localhost:8000/health/ready
```

Compose starts PostgreSQL with pgvector, waits for it to become healthy, then runs migrations and imports the bundled snapshot in the one-shot `prepare` service. The app starts after `prepare` exits successfully. Once readiness returns `{"status":"ready"}`, open [http://localhost:8000](http://localhost:8000) in a browser. If startup is still in progress, check `docker compose ps -a` and `docker compose logs database prepare app` before checking readiness again.

The first build may download images and Python packages. The running demo uses local token-hash embeddings and requires no API key or model calls. The Compose app binds to loopback, and PostgreSQL is accessible to the Compose services. To stop the demo, run `docker compose down`. The named database volume persists across restarts.

## Try the transfer and follow-up

> **Fan** · Can I stay to the end of Neon Orchard and still get into Glass Harbor?
>
> **Backstage** · No. You’d be 7 minutes late. Neon Orchard ends at Dune Stage at 20:40. Glass Harbor now starts at Glasshouse at 21:00. The 12-minute walk gets you there at 20:52. Last entry is 20:45, inclusive. Leave by 20:33 using the listed walk time and allow extra time for crowds.
>
> **Fan** · What about my backpack?
>
> **Backstage** · Backpacks are prohibited at Glasshouse. Small hand-carried bags up to A4 size are permitted.

Open **Sources** to see the set end (S01), the venue change (U03), the walk (W05), and the entry cutoff (V04). The bag follow-up uses the updated destination and its bag policy (U03 and V06). **Schedule history · superseded** shows the former Main Field listing (S02).

## How it works

- **FastAPI** serves the browser UI and chat API from the same origin. Server-side sessions retain the resolved venue for follow-ups. The browser binds each transcript to its session and revision, and a stale turn receives HTTP 409.
- **PostgreSQL and pgvector** store versioned snapshots, indexed full-text records, and embeddings. Ingestion validates fixture records and activates a complete snapshot atomically. Retrieval fuses keyword and vector ranks, then uses exact lookups for the act, day, venue, route, and policies. Published updates retire their predecessors from current results and preserve them in history.
- **LangGraph** runs a bounded turn from intent resolution through retrieval, calculation, and validation. Python calculates arrival and latest departure against an inclusive entry cutoff. Answers are rendered from checked facts with short source extracts. Optional LangChain provider adapters are disabled in the Compose demo.

The offline demo uses curated names and aliases, constrained question and policy forms, and fixed walking durations from one snapshot. Ambiguous names or bag sizes prompt a clarification. Missing routes, unsupported policies, and contradictory evidence can leave a question unanswered. The demo uses listed walking durations and does not estimate crowd delays.

## Verification and status

To run the offline tests from the repository root with Python 3.12:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt httpx==0.28.1
BACKSTAGE_DB_TEST=0 .venv/bin/python -B -m unittest discover -s tests -v
```

This exercises the [public demo cases](evals/demo.jsonl), decision regressions, and an in-process API session test. The pgvector integration tests require a separate database and are skipped by this command. The [offline CI workflow](.github/workflows/offline.yml) defines lint, type, coverage, pgvector integration, container build, and Chromium smoke checks, including the backpack follow-up and stale-tab response.

Live inference and the keyword, vector, and hybrid retrieval benchmark remain pending, as does deployment verification. See the [architecture](docs/design.md) and [evaluation plan](docs/evaluation.md).
