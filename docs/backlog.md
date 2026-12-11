# Backstage delivery plan

Michael coordinates five work items for the FEST Kanban board. These stable planning names are separate from Jira issue keys. Use the Agents account for squad writes, verify assignment after creation and record the returned key once. Record dependencies and evidence in each issue. Never create a duplicate when a previous request has an unknown outcome.

At project startup, automatically verify the Agents connection and check that the FEST board has real columns in the intended order with corresponding Jira statuses and available workflow transitions. The intended board order is **To Do → In Progress → Code Review → Ready For Testing → Testing → QA Failed → Evidence Review → Approved → Deployed to Production → Removed from MVP → Demo verified**. Preserve **Done** for completed non-release tasks when available. Use QA Failed for failed verification and Removed from MVP for scope removals. Report each provisioning gap once and continue eligible work on available stages. Hold work that requires a missing stage or transition, and never bypass QA, required approvals or holds.

| Reference | Owner | Work and evidence | Depends on |
| --- | --- | --- | --- |
| scope | Jim | Define the one-minute festival demo and acceptance criteria. Cover the venue change, bag policy, ambiguous acts, and unsupported questions. | Product direction |
| design | Dwight | Specify version filtering before ranking, candidate expansion by exact IDs, citation validation, failure states and a single-service architecture. | scope |
| build | Ryan | Implement the UI, idempotent PostgreSQL ingestion, hybrid retrieval and bounded conversation graph. Test arithmetic and follow-ups. Add a container, CI, timeouts, usage caps, sanitized logs and readiness. | design |
| review | Dwight | Independently review the feature commit, require CI and resolve blocking findings. Record the reviewed SHA. A new commit needs a fresh verdict. | build |
| verify | Pam | Verify that revision with the frozen evaluation set and real model. Record staging smoke, persistence and rollback evidence, with failures and limitations. | review and an authorized target |

The VM scheduler reads `.squad/dispatch.json`, checks the verified Blocks dependencies, reserves each eligible issue once and hands it to the assigned role’s Herdr Codex tab. Pam’s verification also requires an authorized target. Public deployment and new spend require explicit approval.
