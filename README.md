# Backstage

**Live demo — pending authorization and verification**

**Recorded fallback — pending authorization and verification**

Try the local demo below without an API key. Select **Check the Neon Orchard transfer**, expand **Sources**, then select **What about my backpack?** to see how the venue change affects the follow-up.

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

The first build may download images and Python packages. With default settings, the running demo uses local token-hash embeddings and requires no API key or model calls. The Compose app binds to loopback, and PostgreSQL is accessible to the Compose services. To stop the demo, run `docker compose down`. The named database volume persists across restarts.

The empty message box suggests one next question that the records can answer. Press **Tab** to put it in the box as plain text, then send it yourself. Each answer brings a new suggestion. Without AI, the suggestion comes from a fixed list.

### Switch on AI suggestions

Switching on AI suggestions is paid use of your OpenAI account, so only do it when you accept the cost. Give the local app three settings through the shell environment, then start it:

```sh
export LIVE_PROVIDER_ENABLED=1
export OPENAI_API_KEY=<your key>
export DAILY_PROVIDER_TOKEN_CAP=<positive integer>
docker compose up --build -d
```

With these settings, the model also helps interpret free-text questions, and it writes suggested questions. Every model call counts against `DAILY_PROVIDER_TOKEN_CAP`. If a call fails or the cap is used up, the app falls back to its fixed questions and the free-text rules. Leave `LIVE_PROVIDER_ENABLED` unset or `0` to turn this off again. If the key is empty, the app starts without AI and logs one warning.

## Optional local live demo

Paid use requires separate authorization. The default Compose command leaves live mode disabled. The optional `live` profile uses a separate database volume, the same version-pinned pgvector PostgreSQL image and native host architecture selection, including on ARM64 hosts with compatible images. It uses the same loopback port as the offline app. Stop the offline stack first.

After authorization, supply your own `OPENAI_API_KEY` and a positive integer `DAILY_PROVIDER_TOKEN_CAP` through the shell environment. Keep both out of browser code, source control, screenshots and recordings. The cap covers ingestion, chat and suggested-question reservations in the live database. Failed calls retain their reservations. A fresh volume starts a new quota ledger.

```sh
docker compose --profile live up --build -d live-app
docker compose --profile live ps -a
curl --fail --show-error http://localhost:8000/health/ready
```

The live preparation service migrates the database and precomputes embeddings for the synthetic snapshot. Reusing the same snapshot and embedding model skips embedding ingestion. The live app accepts only the displayed presets. It requires a matching embedding model, successful query embedding and retrieval, and a provider verdict consistent with the checked fixture answer. Missing budget or unavailable inference leaves the question unanswered. Stop with `docker compose --profile live down`.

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
- **LangGraph** runs a bounded turn from intent resolution through retrieval, calculation, and validation. Python calculates arrival and latest departure against an inclusive entry cutoff. Answers are rendered from checked facts with short source extracts. Optional LangChain provider adapters are disabled in the default Compose demo.

The offline demo uses curated names and aliases, constrained question and policy forms, and fixed walking durations from one snapshot. Ambiguous names or bag sizes prompt a clarification. Missing routes, unsupported policies, and contradictory evidence can leave a question unanswered. The demo uses listed walking durations and does not estimate crowd delays.

## Verification and status

To run the offline tests from the repository root with Python 3.12:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt httpx==0.28.1
BACKSTAGE_DB_TEST=0 .venv/bin/python -B -m unittest discover -s tests -v
```

This exercises the [public demo cases](evals/demo.jsonl), decision regressions, and an in-process API session test. The pgvector integration tests require a separate database and are skipped by this command. The [offline CI workflow](.github/workflows/offline.yml) defines lint, type, coverage, pgvector integration, container build, and Chromium smoke checks, including the backpack follow-up and stale-tab response.

Live inference, ARM64 startup, the keyword, vector, and hybrid retrieval benchmark, recording and deployment verification remain pending. After independent review and passing CI, freeze the candidate revision. With separate paid verification authorization, check fresh and repeated ingestion, real query embeddings, grounded inference, browser citations and history, follow-up context, rejected free text, quota exhaustion, concurrency and provider outage on that revision. Verify the recorded fallback independently before linking it. Attach sanitized revision, CI results, browser evidence and limit outcomes to the epic. Exclude secrets, session identifiers and private interfaces. Public activation requires separate authorization and verification before adding a live link. See the [architecture](docs/design.md) and [evaluation plan](docs/evaluation.md).
