# Backstage delivery plan

Michael coordinates five work items for the FEST Kanban board. These stable planning names are separate from Jira issue keys. Use the Agents account for squad writes, verify assignment after creation and record the returned key once. The team's three statuses are To Do, In Progress and Done. Record dependencies and evidence in each issue. Never create a duplicate when a previous request has an unknown outcome.

| Reference | Owner | Work and evidence | Depends on |
| --- | --- | --- | --- |
| scope | Jim | Define the one-minute festival demo and acceptance criteria. Cover the venue change, bag policy, ambiguous acts, and unsupported questions. | Product direction |
| design | Dwight | Specify version filtering before ranking, candidate expansion by exact IDs, citation validation, failure states and a single-service architecture. | scope |
| build | Ryan | Implement the UI, idempotent PostgreSQL ingestion, hybrid retrieval and bounded conversation graph. Test arithmetic and follow-ups. Add a container, CI, timeouts, usage caps, sanitized logs and readiness. | design |
| review | Dwight | Independently review the feature commit, require CI and resolve blocking findings. Record the reviewed SHA. A new commit needs a fresh verdict. | build |
| verify | Pam | Verify that revision with the frozen evaluation set and real model. Record staging smoke, persistence and rollback evidence, with failures and limitations. | review and an authorized target |

Once scope is settled, Pam can prepare the evaluation set while Dwight completes the design and Ryan prepares CI. No automated promotion, paid service or public deployment is implied.
