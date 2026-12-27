# Backstage

**Can I stay until the end of this set and still catch the next one?**

Backstage is a festival assistant for Sidewave, a fictional festival. It answers from published set times, schedule changes, walking times and venue rules, and shows its sources. It runs as a local demo on the [Sidewave snapshot](data/sidewave.json).

![Backstage chat answering that the visitor would be 7 minutes late, with a transfer timeline, the next suggested question and the hint "Tab accepts the suggestion"](https://raw.githubusercontent.com/roy-melamed/roy-melamed/main/images/backstage.png)

## Run the local demo

From the repository root, with Docker running and Docker Compose v2 available, run:

```sh
docker compose up --build -d
docker compose ps -a
curl --fail --show-error http://localhost:8000/health/ready
```

Compose starts PostgreSQL with pgvector, waits for it to become healthy, then runs migrations and imports the bundled snapshot in the one-shot `prepare` service. The app starts after `prepare` exits successfully. Once readiness returns `{"status":"ready"}`, open [http://localhost:8000](http://localhost:8000) in a browser. If startup is still in progress, check `docker compose ps -a` and `docker compose logs database prepare app` before checking readiness again.

The first build may download images and Python packages. With default settings, the running demo uses local token-hash embeddings and requires no API key or model calls. The Compose app binds to loopback, and PostgreSQL is accessible to the Compose services. To stop the demo, run `docker compose down`. The named database volume persists across restarts.

To try the suggested question, leave the message box empty, press **Tab**, then select **Send**.

## The suggested question

The empty message box suggests one next question. Every suggestion is checked against the current records before it is shown. **Tab** puts it in the box as plain text, and you send it yourself. By default, it comes from a fixed list.

### Switch on AI suggestions

With the settings below, a model writes the suggestions that follow your first question. This is paid use of your OpenAI account, so only do it when you accept the cost. Give the local app three settings through the shell environment, then start it:

```sh
export LIVE_PROVIDER_ENABLED=1
export OPENAI_API_KEY=<your key>
export DAILY_PROVIDER_TOKEN_CAP=<positive integer>
docker compose up --build -d
```

With these settings, the model also helps interpret free-text questions. Every model call counts against `DAILY_PROVIDER_TOKEN_CAP`. If a call fails or the cap is used up, the app falls back to its fixed questions and the free-text rules. Leave `LIVE_PROVIDER_ENABLED` unset or `0` to turn this off again. If the key is empty, the app starts without AI and logs one warning.

## Optional local live demo

This is a different mode from AI suggestions, and it is also paid use. The default Compose command leaves it disabled. The optional `live` profile uses a separate database volume, the same version-pinned pgvector PostgreSQL image and native host architecture selection, including on ARM64 hosts with compatible images. It uses the same loopback port as the offline app. Stop the offline stack first.

Supply your own `OPENAI_API_KEY` and a positive integer `DAILY_PROVIDER_TOKEN_CAP` through the shell environment. Keep both out of browser code, source control, screenshots and recordings. The cap covers ingestion and chat reservations in the live database. Failed calls retain their reservations. A fresh volume starts a new quota ledger.

```sh
docker compose --profile live up --build -d live-app
docker compose --profile live ps -a
curl --fail --show-error http://localhost:8000/health/ready
```

The live preparation service migrates the database and precomputes embeddings for the synthetic snapshot. Reusing the same snapshot and embedding model skips embedding ingestion. The live app accepts only the displayed presets and offers no suggested question. It requires a matching embedding model, successful query embedding and retrieval, and a provider verdict consistent with the checked fixture answer. Missing budget or unavailable inference leaves the question unanswered. Stop with `docker compose --profile live down`.

## Try the transfer and follow-up

In the local demo, select **Check the Neon Orchard transfer**, then **What about my backpack?**

> **Fan** · Can I stay to the end of Neon Orchard and still get into Glass Harbor?
>
> **Backstage** · No. You’d be 7 minutes late. Neon Orchard ends at Dune Stage at 20:40. Glass Harbor now starts at Glasshouse at 21:00. The 12-minute walk gets you to Glasshouse at 20:52. Last entry is 20:45, inclusive. Leave by 20:33 using the listed walk time and allow extra time for crowds.
>
> **Fan** · What about my backpack?
>
> **Backstage** · Backpacks are prohibited at Glasshouse. Small hand-carried bags up to A4 size are permitted.

Open **Sources** to see the set end (S01), the venue change (U03), the walk (W05), and the entry cutoff (V04). The bag follow-up uses the updated destination and its bag policy (U03 and V06). **Schedule history · superseded** shows the former Main Field listing (S02).

## How it works

One chat turn, and where the next suggested question comes from:

```mermaid
flowchart TD
    question["Visitor question"] --> resolve["Resolve the question: acts, venues, day and intent, using session context"]
    resolve -. "AI on and no intent found" .-> interpret["Model proposes an intent, which code checks"]
    interpret -.-> search
    resolve --> search["Retrieve: keyword and vector search over current records"]
    search --> lookup["Exact lookups: set times, walks, last entry, bag rules"]
    lookup --> calculate["Calculate in Python"]
    calculate --> validate["Validate against the retrieved records"]
    validate --> answer["Answer with sources"]
    answer --> source{"Suggested question: is AI on?"}
    source -- "no" --> list["Fixed list"]
    source -- "yes" --> model["Model proposals, then the fixed list as fallback"]
    list --> check["Check against current records"]
    model --> check
    check --> box["Suggestion in the empty message box"]
    box -- "Tab, then Send" --> question
```

- **FastAPI** serves the browser UI and chat API from the same origin. Server-side sessions retain the resolved venue for follow-ups. The browser binds each transcript to its session and revision, and a stale turn receives HTTP 409.
- **PostgreSQL and pgvector** store versioned snapshots, indexed full-text records, and embeddings. Ingestion validates fixture records and activates a complete snapshot atomically. Retrieval fuses keyword and vector ranks, then uses exact lookups for the act, day, venue, route, and policies. Published updates retire their predecessors from current results and preserve them in history.
- **LangGraph** runs a bounded turn from intent resolution through retrieval, calculation, and validation. Python calculates arrival and latest departure against an inclusive entry cutoff. Answers are rendered from checked facts with short source extracts. Optional LangChain provider adapters are disabled in the default Compose demo.

The offline demo uses curated names and aliases, constrained question and policy forms, and fixed walking durations from one snapshot. Ambiguous names or bag sizes prompt a clarification. Missing routes, unsupported policies, and contradictory evidence can leave a question unanswered. The demo uses listed walking durations and does not estimate crowd delays.

## How it is built

[AI Squad V2](https://github.com/roy-melamed/ai-squad-v2) works on this project now. A person assigns an epic in Jira, an agent builds each ticket, and another agent run reviews it. The squad merges it into `stage`, and a person approves the finished result.

## Verification and status

The local demo answers questions about set times, walks, last entry, bags and transfers, with sources. It keeps context for follow-ups and suggests a next question.

Not done yet:

- There is no public demo.
- The retrieval methods have not been compared by measurement with a real model.

To run the offline tests from the repository root with Python 3.12:

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt httpx==0.28.1
BACKSTAGE_DB_TEST=0 .venv/bin/python -B -m unittest discover -s tests -v
```

This exercises the [public demo cases](evals/demo.jsonl), decision regressions, and an in-process API session test. The pgvector integration tests require a separate database and are skipped by this command. The [offline CI workflow](.github/workflows/offline.yml) defines lint, type, coverage, pgvector integration, container build, and Chromium smoke checks, including the backpack follow-up and stale-tab response.

See the [design](docs/design.md) and the [evaluation plan](docs/evaluation.md).
