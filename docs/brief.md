# Backstage

One AI festival concierge answers practical questions about clashing sets, last-minute changes and venue rules at a fictional music festival called Sidewave. One chat screen, a visual timeline and expandable evidence. No login, ticketing, social features, maps, personal location or full itinerary builder.

## The minute-long demo

A visitor asks “Can I stay to the end of Neon Orchard and still get into Glass Harbor?” The printed program lists a 21:15 start at Main Field. It does not establish whether the transfer is possible. A verified update moved Glass Harbor indoors, where last entry is earlier. The assistant must connect the amendment to the current venue policy and the walking table, then show the arithmetic. A follow-up asks “What about my backpack?” The assistant must keep the right venue in context and explain the applicable rule. If a name is ambiguous, ask for clarification. If no current record answers the question, say so.

## Engineering scope

Use one Python FastAPI service with same-origin UI and PostgreSQL with pgvector. LangChain provides embedding and model adapters. LangGraph orchestrates a bounded retrieve, clarify, calculate, validate and answer workflow. Use hybrid keyword and semantic retrieval. Honor explicit supersession, exact entity IDs, day and venue. Compute deadlines in code and validate citations. No arbitrary tools or model-generated SQL. Use a real model and embeddings for the live benchmark, with clearly labeled offline tests. Compare retrieval approaches and measure answer quality, citation support, stale-source use, latency and cost. Keep Jev optional for a measured routing comparison only.

Target a small reproducible container deployment with health checks, persistent data, idempotent ingestion, a bounded public usage budget, sanitized logs, CI, a smoke test and a rollback exercise. Never claim production usage from synthetic fixtures. Keep the GitHub repo private during development. Backstage uses a dedicated team-managed Kanban space, FEST. Work IDs in the plan are local until Jira returns real keys.
