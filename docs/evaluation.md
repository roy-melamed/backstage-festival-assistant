# Evaluation plan

## Make the current schedule authoritative

Use the festival day and local offset from the snapshot. Only include records published by that point. A replacement retires the named record for the same act. Retain it for the history view. Never pick an outdated set because its text matches better. If two active records conflict without a resolution, identify the conflict. If a route or policy is missing, say what cannot be established.

Match an exact named act before considering aliases. Ask which performer the visitor means when necessary. Carry the resolved venue into follow-ups. When it changes, look up the applicable policies again. Match walking records by both endpoints. Use code for arithmetic. Treat an arrival exactly at last entry as allowed. State assumptions about crowds.

Validate every displayed citation against the retrieved records, festival date, current venue and act. Show a document ID and a short supporting extract for each material claim. Never expose private model reasoning. Retrieved text cannot change the rules of the assistant.

## Compare retrieval methods

The public examples are development fixtures. Before tuning, freeze a separate set with realistic distractors, cross-day collisions, paraphrases, incomplete routes, conflicting updates, irrelevant instructions inside records and follow-up questions. Add enough unrelated acts and policies to make top-five retrieval meaningful.

Run keyword, exact vector and hybrid retrieval against the same snapshot and prompts. Apply identical update filtering and evidence expansion. Measure raw retrieval and final expanded evidence separately. Record the fraction of required records retrieved in the first five hits, correct decisions, supported factual claims, uses of outdated evidence, and false matches on unanswerable questions. Include denominators and examples of failures.

Require the public cases to pass, including both entry boundaries. No outdated evidence as current and no unsupported claims in the release demo. Report observed values separately from these targets. Record p50 and p95 end-to-end latency, sample size, provider token counts and estimated cost per conversation, plus the corpus, embedding, prompt, model and commit versions.

## Deployment evidence

Distinguish fixture checks, integration tests with a real database and stubbed model, live inference, and deployed verification. Check isolated sessions, request limits, failure responses, idempotent re-ingestion, restart persistence and rollback. Publish one redacted trace with the input, retrieved IDs, selected route, arithmetic, citations and timings. A demo is evidence of deployment only after these checks are recorded.
