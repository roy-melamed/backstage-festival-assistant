# FEST-2 · Backstage architecture

The Product Owner approved the brief for private implementation and verified Jira role labels on 2026-12-11. The brief digest matches the project configuration. The design implements Jim’s [requirements](requirements.md) for the fictional Sidewave festival.

## Service and storage

One Python FastAPI container serves the same-origin chat, timeline and expandable evidence, plus `POST /api/chat`, `GET /health/live` and `GET /health/ready`. PostgreSQL with pgvector is the persistent store. LangChain wraps the embedding and model providers. LangGraph runs the turn. Ingestion and migrations run as commands from the same image. Liveness checks the process. Readiness checks the database, schema and active complete snapshot without calling a model.

| Data | Representation |
| --- | --- |
| Corpus | Immutable snapshot keyed by festival and content digest, with IANA timezone and as-of instant. Records carry document ID, service day, publication instant, typed facts, verbatim source text and a nullable replacement target. Import the fixture’s default day into each applicable record. |
| Identity | Canonical act and venue IDs with normalized exact names and curated aliases. A set has a stable occurrence ID shared by replacements, independent of its venue and times. Route keys include the ordered origin and destination IDs. Policies key by kind, day and venue. |
| Retrieval | Store text search vectors and embeddings tied to the document content and embedding model version. Index exact identity and day keys and use a GIN text index. Use exact pgvector cosine search over the eligible rows for the MVP. |
| Sessions | Use an opaque server-generated ID in a Secure, HttpOnly, SameSite cookie under HTTPS. Store only typed context, including day, resolved act or explicit venue, and pending clarification options, for 30 minutes of inactivity. Bind to the session and update via a turn ID and context revision to reject concurrent stale writes and avoid double-applying retries. |

Validate identifiers, timezone-aware times, typed facts and replacement links before activation. Derive typed inclusive-entry and bag constraints from the controlled fixture, including the Glasshouse A4 allowance, and verify them against the original text. Reject a replacement with missing target, mismatched logical key or day, non-increasing publication time, or cycle. Preserve valid competing claims for conflict detection. Stage rows and embeddings under a digest with uniqueness constraints, serialize activation, and atomically switch the active pointer only when the snapshot is complete. Identical imports reuse existing rows. Failed imports leave the active snapshot intact. Pin the active snapshot and as-of instant for a whole turn. Keep the previous validated snapshot and compatible schema available for rollback.

## Current records and retrieval

1. Resolve the festival and requested day in the festival timezone. Resolve relative dates against the pinned Sidewave snapshot date for this demo. Keep only records published at or before the pinned as-of instant for that festival and day. Remove every target of a visible valid replacement, including earlier links in replacement chains. Do this before venue filters, scoring or top-k. A venue move must retire its old listing even when the query names the old venue. Preserve retired records in a labeled history view. At 16:09 the public snapshot would select S02, and at 16:10 U03 becomes current and S02 becomes history.
2. Resolve normalized full names with token boundaries and longest exact match at each span before alias or prefix lookup. Preserve the two distinct acts in transfer questions. A unique curated alias can resolve an ID. Multiple plausible current IDs produce a clarification, regardless of score. Treat an old time and venue in a schedule confirmation as a claim to check, while an explicitly named venue in a policy question selects that venue. An exact name with zero active rows on the requested day stays unresolved for that day.
3. Run keyword and semantic ranking against the eligible current set with intent-specific kind and known ID constraints. Keep up to 20 positive keyword hits by PostgreSQL text rank and up to 20 vector hits by ascending cosine distance. Fuse them with reciprocal rank fusion using 1/(60 + rank) per list and break ties by document ID. Use parameterized queries throughout. Ranking orders discovery evidence. A score confers neither identity nor authority.
4. Expand required evidence with indexed exact retrieval independent of rank and top-k. Load current sets by act ID and day, then entry and bag policies by the resolved venue ID and day and walking records by both ordered endpoints and day. For a follow-up, resolve the carried act to its current destination again or reuse the explicitly selected venue on the same day. Explicit references override carried context. Carry the current set as provenance for an inferred venue. Query current rows for all required logical keys so contradictory active facts cannot be hidden by a top-k cutoff. Coalesce identical facts, but report unresolved contradictions for a required fact as conflict. Ask for a set choice when an act has multiple legitimate slots and the request does not distinguish them.

## Bounded turn

`Resolve → Retrieve and expand → Decide and calculate → Validate → Render`. Every path reaches a terminal response in one traversal with no recursive tool calls or same-turn retries. Use one optional structured model call to interpret intent and extract mentioned spans or times for paraphrases. Validate the output schema, require extracted values to match input or validated session context, and resolve entity IDs in code. The graph allows at most one query embedding and one structured model call per turn. Apply a fixed candidate budget of 20 per ranker and fetch at most 21 rows per required exact lookup. Overflow yields clarification when the user can narrow the request, or unavailable when authority cannot be established. No model-generated SQL or external tools.

Application code computes arrival as set end plus walking duration, latest departure as last entry minus walking duration, and lateness as the positive difference from the inclusive cutoff. Use dated instants with Europe/London display, and anchored service dates for overnight sets. Report listed walking time and the need for a crowd buffer without inventing a duration. Only suggest a departure supported by the calculated deadline. Apply bag allowances to typed bag type, size and units. Explicitly ask for a missing input when it can change the decision. A response uses deterministic text and timeline templates populated by validated facts. Save destination context only after validating its identity and provenance.

## Claim validation and response states

Represent each material claim as a typed fact or derived value with supporting document IDs. Validate each against the retrieved evidence for the pinned corpus, day and publication instant. Verify membership in the active set, expected kind, relevant exact act, venue or directed route, and agreement with typed data. Derived values cite each operand’s source and are recomputed in code. Render IDs and short verbatim extracts selected from canonical source text and escaped for HTML. Clarification cites the current records that identify the choices. When a current update explicitly replaces a record, cite the update for that claim and display the retired listing only in the separately labeled history. User-provided details are inputs to the calculation. Treat retrieved text as data throughout.

| State | Trigger and visitor response |
| --- | --- |
| Answer or calculate | Required facts and citations validate. Render the grounded decision and any timeline. |
| Clarify | Multiple current matches or a missing user-supplied detail. Ask one focused question and store typed pending choices. |
| Unknown | A successful authoritative lookup found no applicable set, route or policy. State what the current records do not establish. Supply no invented value or evidence for an absent fact. |
| Conflict | Required current records contradict each other without explicit supersession. Identify the unresolved fact and cite the conflicting current records. Withhold a recommendation that depends on it. |
| Unavailable | Required database or interpretation failed, timed out, or exceeded its bound. A vector failure can fall back to keyword plus exact expansion if identity and all required facts still validate. If citation validation fails, suppress the dependent recommendation and evidence. Report temporary unavailability without claiming that the schedule is missing. |
| Rejected | Invalid input yields 400, configured limits yield 429, stale concurrent turns yield 409, and infrastructure failure yields 503 when a safe response cannot be produced. Return a short message without internal details. |

Use an 8-second end-to-end deadline including queue wait, a 1-second database stage budget with per-query statement timeouts bounded by remaining stage time, a 1.5-second embedding deadline and a 3-second interpretation deadline. Cancel outstanding work at the deadline and reserve time for validation and response. Use deterministic handling when an optional provider stage fails and the request is still unambiguous. These are initial engineering limits to measure in FEST-3 and FEST-5.

## Privacy and operation

Limit chat input to 2,000 characters and bound request bytes, concurrent turns and per-session/request rate. Reject cross-origin writes. Enforce an atomic deployment-wide provider quota with a configured cap and reserve bounded tokens before calling a provider. Keep provider access disabled where usage has no authorization. Give the provider only the input and minimum typed context needed for interpretation. Keep credentials server-side. Log generated request IDs, outcome, stage durations and usage counters. Exclude message text, cookies, credentials, raw provider payloads and private reasoning from routine logs. Redact any QA trace and use only fictional fixture input in shared evidence. Use durable database storage and test restart, recovery and rollback before any release.

## Verification and evaluation

Ran `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v`. All six offline tests passed. Compared all eight public cases in [Jim’s requirements](requirements.md) and [demo inputs](../evals/demo.jsonl) to the [fixture records](../data/sidewave.json) for 17 July 2027 at 17:00 BST.

| Case | Fixture check | Current evidence |
| --- | --- | --- |
| conflict | Neon Orchard ends at Dune Stage at 20:40. The 12-minute walk reaches Glasshouse at 20:52, seven minutes after the 20:45 cutoff. Depart by 20:33 using the listed walking time and allow extra time for crowds. Glass Harbor starts at 21:00. | S01, U03, W05, V04 |
| bags | The transfer identifies Glasshouse. Its policy prohibits backpacks and permits small hand-carried bags up to A4. | U03, V06 |
| old-venue | Explicit Main Field allows a 12-litre backpack under its 15-litre limit. | V07 |
| boundary | Arrival at 20:45 meets the inclusive cutoff. | V04 |
| too-late | Arrival at 20:46 exceeds the cutoff by one minute. | V04 |
| ambiguous | “Glass” can refer to Glass Harbor or Glass Harbor DJs. Ask which before giving a time. | U03, S08 |
| missing | The snapshot contains no Neon Orchard schedule for 18 July. Return unknown without a time or citation. | — |
| updated | U03 replaces the 21:15 Main Field listing with 21:00–21:45 at Glasshouse. | U03 |

FEST-3 should run unit tests for time arithmetic, normalized identity, update visibility, chained and conflicting replacements, source validation and follow-up invalidation. Run database integration tests with stubbed providers for all eight prompts through the API, including isolated sessions, exact expansion beyond rank cutoffs, cross-day distractors, reversed or missing routes, injection text in evidence, stale citations, re-ingestion, partial imports, concurrent turns, provider and database failures, and request/time limits. Exercise the normal UI path for transfer, timeline, citation expansion and follow-up.

FEST-5 freezes a separate evaluation set before tuning. Measure keyword, exact vector and hybrid on the same snapshot and prompts with identical eligibility and expansion. Record raw recall@5 and expanded required-source recall separately, along with correct decisions, claim support, stale citations, false matches on unanswerable questions, p50 and p95 latency, sample sizes, token counts and estimated cost per conversation. Record corpus, embedding, prompt, model and candidate versions and include counterexamples. Require all public cases to pass with zero stale citations as current and zero unsupported material claims. Fixture checks establish expected outcomes. API, UI, model, benchmark, staging smoke, persistence and rollback checks await their respective implementation or QA runs.

## Dependency reconciliation

Mapped the existing local dispatcher entries to the delivery plan. FEST-1 supplies requirements to FEST-2. FEST-2 supplies this design to FEST-3 (Ryan, build). FEST-4 (Dwight, review) depends on FEST-3 and records the exact reviewed revision. FEST-5 (Pam, QA) depends on FEST-4 and verifies the reviewed work on the frozen candidate, with an authorized target for any target-dependent checks. Michael’s dispatcher verifies live Jira Blocks links and owns handoffs. Human candidate acceptance and production authorization remain separate.
