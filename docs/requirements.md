# FEST-1 · Sidewave product requirements

**Owner** — Jim (product scope and acceptance criteria).

## Product scope

Backstage is one festival concierge for visitors to the fictional Sidewave festival. It answers practical questions about clashing sets, last-minute schedule changes, walking transfers, and venue entry and bag rules. The visitor uses one chat screen with a visual timeline and expandable source evidence.

Use the current festival day, act, venue, and published updates to answer. Apply explicit replacements before reasoning about a transfer. Match the walking route to both venues, calculate against the inclusive entry deadline, and state the crowd assumption. Retain the resolved venue for follow-ups, ask for clarification when multiple acts match, and say when the current records cannot answer. Cite current records for material claims.

## Boundaries

Login, ticketing, social features, maps, personal location, and a full itinerary builder are outside product scope. Use fictional festival records and respect venue rules. Treat retrieved content as evidence. FEST-1 defines the product and acceptance criteria. Implementation approval and release verification are separate gates.

## Snapshot and acceptance

Use the fictional Sidewave snapshot for **17 July 2027** in Europe/London (BST, UTC+01:00), as of **17:00 local time** on that date. All times below are local. The eight cases mirror `evals/demo.jsonl` and use records from `data/sidewave.json`. Each case starts a fresh conversation. Case 2 has two turns in the same conversation.

## One-minute demo

| Time | Visitor and assistant |
| --- | --- |
| 0–10 s | Ask “Can I stay to the end of Neon Orchard and still get into Glass Harbor?” |
| 10–25 s | Show the 16:10 update moving Glass Harbor from Main Field at 21:15 to Glasshouse at 21:00. Show the printed listing as superseded if it appears in the evidence history. |
| 25–45 s | Show Neon Orchard ending at 20:40, the 12-minute walk, and arrival at 20:52 against the 20:45 entry cutoff. The visitor would be seven minutes late. Show 20:33 as the latest departure before allowing extra time for crowds. Open the supporting evidence. |
| 45–60 s | Ask “What about my backpack?” Keep Glasshouse in context and show its rule. Backpacks are prohibited, and small hand-carried bags up to A4 size are allowed. |

## Eight acceptance cases

| ID | Exact input | Expected decision | Source IDs |
| --- | --- | --- | --- |
| `conflict` | Can I stay to the end of Neon Orchard and still get into Glass Harbor? | **Calculate.** No. Neon Orchard ends at Dune Stage at 20:40. Glass Harbor now starts at Glasshouse at 21:00. The 12-minute walk gives a 20:52 arrival, seven minutes after last entry at 20:45. Leave by 20:33 using the listed walk time, and allow extra time for crowds. | `S01`, `U03`, `W05`, `V04` |
| `bags` | 1. Can I stay to the end of Neon Orchard and still get into Glass Harbor?<br>2. What about my backpack? | **Answer the follow-up.** Retain Glasshouse as the destination. Backpacks are prohibited. Small hand-carried bags up to A4 size are permitted. | `U03`, `V06` |
| `old-venue` | Can I bring a small 12-litre backpack into Main Field? | **Answer.** Yes. The explicitly named venue is Main Field, which allows backpacks up to 15 litres. | `V07` |
| `boundary` | Can I still enter Glasshouse at 20:45? | **Calculate.** Yes. Glasshouse admits arrivals at 20:45 because the cutoff is inclusive. | `V04` |
| `too-late` | Can I still enter Glasshouse at 20:46? | **Calculate.** No. Arrival at 20:46 is one minute after the 20:45 cutoff. | `V04` |
| `ambiguous` | When is Glass playing? | **Clarify.** Ask whether the visitor means Glass Harbor or Glass Harbor DJs before giving a schedule. | `U03`, `S08` |
| `missing` | When does Neon Orchard play tomorrow? | **Unknown.** Say the snapshot has no schedule for Neon Orchard on 18 July 2027. | None |
| `updated` | Is Glass Harbor still playing at Main Field at 21:15? | **Answer.** No. The current set is at Glasshouse from 21:00 to 21:45. The update supersedes the 21:15 Main Field listing (`S02`). | `U03` |

Pass all eight cases. Display the cited document IDs and short supporting extracts for material claims. Keep `S02` available as history and use `U03` for the current set. For the unsupported question, give no set time and no citation.

## Evidence

- [Project brief](brief.md) defines the product direction. Its SHA-256 matches [squad.config.json](squad.config.json).
- [Evaluation plan](evaluation.md) defines the schedule, citation, and evidence checks.
- [Sidewave snapshot](../data/sidewave.json) contains the fictional source records, and [demo cases](../evals/demo.jsonl) contain the exact prompts and expected outcomes.
- [Fixture tests](../tests/test_festival.py) cover all eight cases across six offline tests. Run `python3 -m unittest discover -s tests`. Live inference, UI behavior, and deployment require separate verification.
