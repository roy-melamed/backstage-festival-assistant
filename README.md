# Backstage

**Can I stay until the encore and still get into the next show?**

Backstage is a festival concierge for Sidewave, a fictional one-day music festival. It brings together set times, last-minute announcements, walking times and venue policies. Visitors can open the records behind each answer.

## The demo we’re building

> **Fan** · Can I stay to the end of Neon Orchard and still get into Glass Harbor?
>
> **Backstage** · You’d miss last entry by seven minutes. Glass Harbor moved to Glasshouse. Leave Dune Stage by **20:33** at the latest, and a little earlier if it’s crowded.
>
> **Fan** · What about my backpack?
>
> **Backstage** · Glasshouse doesn’t allow backpacks. A hand-carried bag up to A4 size is allowed.

| Local time | What matters | Evidence |
| --- | --- | --- |
| 20:33 | Latest departure before allowing for crowds | 20:45 minus 12 minutes |
| 20:40 | Neon Orchard ends | S01 |
| 20:45 | Glasshouse stops admitting visitors | V04 |
| 20:52 | Arrival if you stay for the entire set | S01 + W05 |
| 21:00 | Glass Harbor starts at its new venue | U03 replaces S02 |

[Read the original festival records](data/sidewave.json). Main Field allows small backpacks under V07. After the move, V06 applies instead. Both records are genuine within the fictional program, but only one applies to this conversation.

## How the assistant will work

One FastAPI app will serve a chat, a timeline and an evidence drawer. PostgreSQL full-text search and pgvector will retrieve records. LangChain will connect the model and embeddings. LangGraph will manage the conversation, including clarifications, a deterministic time calculator and citation checks.

The first experiment compares keyword, vector and hybrid search on the same questions. A useful answer must select the current source, apply the right rule and show its evidence. [Read the evaluation plan](docs/evaluation.md).

## Project status

The design, sample records and expected answers are ready. The conversation above is a worked example. Live model evaluation and deployment are pending.

Run the offline fixture checks with Python 3.12 or later.

```sh
python3 -m unittest discover -s tests -v
```

[Product brief](docs/brief.md) · [Delivery plan](docs/backlog.md) · [Evaluation cases](evals/demo.jsonl)
