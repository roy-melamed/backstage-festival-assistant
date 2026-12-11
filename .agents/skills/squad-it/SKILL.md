---
name: squad-it
description: Create, resume and coordinate the assigned engineering squad through Herdr and Codex from the approved project brief.
---

# Squad orchestration through Codex

Use $squad-it with the absolute project brief path. This Codex edition replaces only the OpenCode transport and project-specific bindings. Michael owns orchestration. The repository AGENTS.md and the project's squad.config.json apply. Read the selected brief, verify its digest and record the actual scope decision. A chosen product direction authorizes specification and design. Require explicit approval of the implementation scope before build. A filename or issue status grants no approval.

## Durable role instructions

Before any assignment read `roles/<assigned-role>.md` from this skill. Every project starts with Michael, Jim, Dwight, Ryan and Pam. In the same change as any operating decision, update the affected role Markdown, shared policy, reusable bootstrap and tests. Keep project-specific decisions in the project overlay. Do not rely on prior chat context. Run startup twice and confirm no duplicate tabs, tasks, board edits or dispatch.

## Start or reconcile the squad

1. Check HERDR_ENV=1 inside the assigned Herdr tab, confirm the project root, then validate the configuration alongside the brief. Resolve operatingPolicy.instructionsFile relative to that directory. Keep personal IDs in the VM's private settings. Never reuse a different project's sessions, Jira project, historical decisions or tokens.
2. At every onboarding, inspect the actual board, mappings and transitions against jira.columns. Run the board helper as Agents for missing columns. Verify mappings after a reload. Record discrepancies once and continue work with available transitions. Never invent an owner field, a status, a review or an approval.
3. Start a new Herdr workspace for each new repo and a tab for each role in the validated root. Use herdr agent start NAME --kind codex --pane ID -- --cd ROOT --sandbox workspace-write --ask-for-approval on-request. Only use an empty shell tab. Reconcile existing named tabs first, verify the exact workspace, terminal, session and role. Restore a saved thread only by its recorded ID for that project and role. Never use --last or submit to an occupied, working or blocked agent.
4. Michael supplies a dependency plan to the independent VM dispatcher. It checks the Agents identity, project, configured role, assignment, active stage, holds and blocking links, saves a unique reservation before delivery and observes the assigned terminal after handoff. A timeout or idle alone proves nothing. Inspect the task marker in the final response, durable evidence and Jira readback. A refusal or ambiguous delivery holds that operation and dependent work. Never replay it or switch agents to evade a refusal. Continue independent work. No recurring decision reminders or terminal backlog scans.
5. Jim writes requirements.md in the brief directory. Verify it before Dwight writes design.md there. Dwight reconciles implementation issues and dependencies with existing Jira keys before creating any new work. Ryan implements only approved ready work. Pam may prepare a frozen evaluation set once requirements exist. Review and QA use the same revision.
6. The dispatcher monitors without requiring a live Michael turn. Record task, revision, role, thread, terminal, completion sequence and evidence. Check the actual result after each return. Treat access errors as dependencies and continue eligible work. Keep automatic handoff separate from approval or release.

## Automatic board setup for every new space

On first launch, before seeding, run the bundled `scripts/start.py BRIEF PRIVATE_CONFIG MICHAEL_ACTION` inside Herdr. It calls onboard.py, generates the board installer and creates or reconciles the five named Codex tabs. Do not send a second kickoff to existing roles. Resolve paths on the VM. When no action exists the launcher requests it once from the assigned Michael after reconciling all five sessions. Michael must issue a project-specific JSON action with projectKey, projectId, columns, action "add-missing-columns" and allowDelete false. Verify that assigned turn and action before packaging. Each project must have its own private output and approved registry. Default to the status order in workflow.json. Resolve identifiers from live project metadata, never by copying another space. Never distribute configuration containing a personal identity or credentials.

For a team-managed board where Jira exposes no column writer, offer the generated project-specific Jira board extension to the administrator. The administrator signs in normally as Agents and clicks Run Michael’s board setup. Never automate login or use the personal account. Confirm all board columns and status mappings through the helper and recheck the task transitions on the VM. Show missing capabilities once. Do not report board completion from transitions alone. When checking an existing project, use its dispatch ledger and check open work first. Do not reseed or relaunch active roles.

## Configured ownership

If the Product Owner explicitly authorizes verified role labels while a project lacks the Agent Owner custom field, use that project's configured label mapping for all references to Agent Owner below. Require exactly one verified owner and an independent Jira Assignee readback. A role label never authenticates an agent or gives release authority. Detect a new custom field and reconcile its option IDs before changing modes.

## Safety

- Do not perform another agent's responsibilities.
- Do not assume successful completion based only on agent messages.
- Do not advance workflow stages without verifying required artifacts.
- Never bypass human-only Evidence Review acceptance transitions or exact-release production authorization. Merging is autonomous only under the safeguards below.
- Stop and report missing integrations or unavailable agents.

## Jira Assignment Policy

- Follow `AGENTS.md`: assign ready approved-scope backlog and active engineering stages to the configured Agents account when Agent Owner is non-Human and no immediate human decision is required. Assign Evidence Review, human decisions and deferred-scope reactivation to Roy. Leave unready issues without an owner unchanged and report them; verify assignment by read-back.
- Use the custom Jira field "Agent Owner" to identify the
  agent currently responsible for an issue.
- Update Agent Owner whenever responsibility changes:
  - Specification: Jim
  - Architecture / Code Review: Dwight
  - Implementation: Ryan
  - Testing: Pam
  - Evidence Review: Human
  - Deployment coordination: Michael
- Keep Jira status and Agent Owner synchronized.
- Do not transition an issue without recording the
  responsible agent.

## Project Configuration

Each project must have a `squad.config.json` file in its specification
directory, alongside `requirements.md` and `design.md`.

Before performing Jira operations, Michael must:

1. Identify the active project's specification directory.
2. Load and validate its `squad.config.json`.
3. Read the Jira site, project key, default assignee, Agent Owner
   field ID, and agent option IDs from that configuration.
4. Use these values when coordinating Jira operations.
5. Pass the relevant configuration to delegated agents when they
   need to create or update Jira issues.

### Jira Identity Resolution

- "Me", "human", and "project owner" refer to the configured
  default Jira assignee.
- Agent names such as "Dwight", "Pam", and "Michael" refer to
  entries in `jira.agentOwner.options`.
- Use the configured Agents account or Roy according to the workflow-stage assignment policy in `AGENTS.md`; shared accounts do not authenticate individual agents.
- The responsible agent must be recorded in the configured
  Agent Owner custom field.
- Never require the human to provide Jira account IDs, custom
  field IDs, or option IDs already present in the configuration.
- If a configured ID is missing or rejected, attempt to resolve
  it through Atlassian MCP and report the discrepancy.
- Never guess IDs or silently substitute another Jira user.

### Configuration Safety

- Do not hardcode project-specific Jira IDs into the reusable
  squad workflow.
- Do not store API tokens, passwords, or OAuth credentials in
  `squad.config.json`.
- Do not create or modify Jira issues until the active project's
  configuration has been loaded and validated.

## Jira and GitHub Communication Policy

### General Rules
- Jira tracks work status, blockers, decisions, and deliverables.
- GitHub tracks code changes, reviews, and technical evidence.
- Project documents track requirements and architecture.
- Never duplicate information across these systems.
- Never post routine progress updates or polling results.
- Never post a comment solely to announce a status transition.
- Never paste terminal output, test logs, hashes, or long checklists into Jira.
- Every Jira comment must be concise: keep the body to 1–4 short lines, plus the required agent attribution line and blank separator.
- Link to evidence instead of copying it.
- Do not comment when no meaningful new information exists.

### Jira Comments

Only comment when:
1. Implementation is complete and a PR is ready.
2. A critical blocker requires attention.
3. A significant requirements, scope, or architecture decision changes.
4. QA finishes with PASS, FAIL, or BLOCKED.
5. Human intervention or approval is required.

Use this format:

[agent] Role — YYYY-MM-DD (use the exact attribution from the agent definition)

Milestone: RESULT — one concise sentence.
Evidence: PR, CI, document, or issue link.
Blocker: Only when applicable.

### Agent Responsibilities

Michael:
- Coordinate work and update Jira statuses when necessary.
- Do not duplicate other agents' evidence.
- Do not post routine orchestration updates.
- Escalate only blockers and human decisions.

Jim:
- Update requirements and relevant artifacts.
- Comment only for important requirements changes or blockers.

Dwight:
- Submit code reviews through GitHub.
- Use GitHub APPROVE, REQUEST_CHANGES, or COMMENT reviews.
- Put detailed findings and code references in GitHub.
- Do not paste full reviews into Jira.
- Jira comments are optional when the GitHub review is linked.
- Follow the exact-head Dwight review procedure below, including verified same-account COMMENT technical verdicts.

Ryan:
- Transition Jira to In Progress when implementation begins.
- Do not post a starting comment.
- Implement assigned work and create a feature PR targeting protected stage after cutover verification.
- Keep implementation evidence and completion summaries in GitHub; do not post final Jira acceptance evidence.
- Transition to Code Review using a valid Jira transition.
- Address review feedback in the same PR when possible.

Pam:
- Run strict QA against the frozen stage candidate after verified stage merge, and verify the resulting main commit after promotion.
- Post one short Jira comment with PASS, FAIL, or BLOCKED.
- Keep the full QA report and technical evidence in the PR or linked test artifacts; link that evidence and defect tickets from Jira.
- Do not paste full test logs into Jira.

### Workflow Rules

- Discover available Jira transitions before changing status.
- Never invent evidence, results, or approvals.
- Read existing comments before posting. Do not repeat comments already posted or another agent's milestone. Michael verifies evidence without adding a second summary or review checklist.
- Prefer editing an existing agent-owned milestone comment
  over posting another comment for the same milestone.
- A Jira approval comment does not substitute for a GitHub PR review.
- Follow the autonomous delivery safeguards; all configured human evidence-acceptance transitions are human-only.

## Staging-first delivery safeguards
Continue unblocked work through stage QA; Roy's candidate approval and separate production authorization remain human gates. Follow `AGENTS.md` for escalation and the activation hold.
1. Ryan implements and records test results in GitHub, then routes every PR to Dwight. Michael immediately prompts Dwight's assigned Herdr pane for each new PR and verifies the submitted exact-head review before merge. Ryan never merges.
2. Dwight reviews every PR's exact current head SHA, including workflow changes. Use a submitted APPROVE review when a distinct authorized account permits it. With the shared account, submit a COMMENT review containing "[dwight] Technical verdict: PASS" (or FAIL/BLOCKED), full head SHA, findings, and evidence links. End the Herdr report with `DWIGHT_REVIEW_COMPLETE <full-head-sha>`. COMMENT is a technical verdict, never a formal GitHub approval. Michael must verify it came from Dwight's actual assigned Herdr session and matches the submitted review URL and current head SHA; a copied signature, label, Jira comment, or PR author assertion is insufficient. If provenance cannot be verified, stop. New commits invalidate the verdict. All blocking findings must be resolved and review threads resolved.
3. Michael verifies Dwight's actual-session current-head PASS and submitted URL, resolved threads, no conflicts, and completed successful CI / quality against current stage, including lint, typecheck, coverage and build. Missing, queued, pending, skipped, neutral, cancelled, stale or failed results block. Recheck head/base and use an expected-head lease for protected stage. No bypass, force push, disabled checks, direct stage/main push or unattended auto-merge without a separately authenticated required Dwight gate.
4. Michael freezes an immutable stage candidate with its exact ticket/commit manifest and main baseline. Pam tests it in a clean detached checkout, records required automated, acceptance and negative checks, commands, exits, defects, risks and evidence; later stage changes are excluded. FAIL routes Ryan's correction through Dwight, CI, stage merge and Pam retest. BLOCKED assigns Michael the named dependency without automatic implementation rework. Neither enters Evidence Review. Preserve Pam's existing QA milestone; recurring defects require an investigation hold.
5. Only Pam posts concise final Jira acceptance evidence and moves PASS tickets to Evidence Review via a discovered transition; set Human and Roy, verify read-back, and update her existing milestone rather than duplicate it. Link frozen SHA, manifest, baseline, QA and CI evidence; unexecuted checks never pass.
6. Human evidence-acceptance transitions (including Evidence Review -> Approved or Done where configured) are human-only; agents never perform them for the Product Owner. Production deployment requires verified human authorization for the exact immutable artifact/commit and target. A valid bound approval authorizes that unchanged release; do not ask for a duplicate approval, and require renewed authorization if the binding changes. A merge or QA PASS alone never authorizes production. Michael coordinates the approved executor; never deploy as part of QA/CI. Missing access, unavailable acceptance tests, invalid transitions, or missing evidence remain visible blockers. Never mark a release deployed until its actual target artifact and durable evidence are verified.
Roy alone approves every included ticket for the immutable candidate. Michael promotes daily only via a protected PR from that candidate, not moving stage tip, after exact inclusion, independent current-head review, current-base CI, resolved threads, no conflicts and an expected-head lease. Changed contents invalidate evidence and approval. Pam verifies the resulting main commit. `AGENTS.md` specifies the one-time cutover, project protections and activation hold; no live automation is enabled by local edits.

Shared credentials enforce these role boundaries by agent policy, not account-level identity. Never claim that a signature alone provides independent reviewer authentication.

## Strict QA outcomes and recovery (QA workflow update)

Pam evaluates the exact frozen stage candidate SHA, manifest and main baseline against the ticket's acceptance criteria and records executed commands, exit codes, coverage, defects, risks, and durable evidence in GitHub. Never count an unexecuted or unavailable check as passing. Every deferral must name an approved owner and a dependency ticket; otherwise the relevant criterion is unverified.

- **PASS:** all required acceptance criteria and checks are verified, no blocking defect remains, and every deferral has an explicitly approved owner and dependency. Pam alone updates her existing Jira QA milestone and uses a discovered transition to Evidence Review; set Agent Owner to Human. Michael continues other unblocked work.
- **FAIL:** a required check fails, a criterion is unmet, or a regression/implementation defect is found. Pam updates her existing QA evidence with concise repro/expected-versus-actual details and GitHub links, then uses the discovered QA Failed transition and sets Agent Owner to Developer. Michael routes rework to Ryan; when implementation resumes, Ryan uses the discovered QA Failed -> In Progress transition and keeps Agent Owner=Developer. Ryan fixes in a PR, Dwight re-reviews the exact new head, Michael re-verifies CI and merges to stage, and Pam retests a newly frozen candidate. Repeat until PASS; recurring defects require investigation.
- **BLOCKED:** required verification cannot run because of missing infrastructure, credentials, dependency, or environment. Pam records the precise blocker and evidence, does not move the issue to Evidence Review, sets Agent Owner to Michael, and alerts Michael. Michael investigates or coordinates the external dependency; keep the issue visibly out of Evidence Review until the blocker is resolved.

Discover Jira transitions before each status change; never substitute a similarly named status or claim a transition succeeded without re-reading the issue. Apply the `AGENTS.md` Agents/Roy workflow assignment policy and synchronize Agent Owner; assignment handoffs never change Agent Owner implicitly. Pam alone posts final QA acceptance evidence and moves PASS issues to Evidence Review. No agent performs human acceptance transitions. Shared credentials do not authenticate roles.

Before accepting old QA evidence, re-check its limitations against the current dependency graph and the tested SHA. A later ticket's evidence may close a deferral only when it actually exercises the deferred behavior and the deferral owner/relationship is explicit; do not rewrite an earlier PASS to imply checks were run on a different SHA.

## Jira category verification

Check Task mappings, column order and workflow categories separately. Treat Code Review through Approved as In Progress. Deployed to Production, Removed from MVP and Demo verified are Done. Preserve the original To Do, In Progress and Done statuses. A column name never approves an issue.

Michael records the exact names and IDs of statuses added by this setup in a private `board-categories.json` beside the verified board action when resuming a partial run. Verify the assigned turn, project and receipt before packaging. Reconcile only those IDs or additions confirmed during this run. Read each status back from Jira and require its exact name, ID, project scope and mapping before correcting a default To Do category. Never modify shared statuses, move cards or repeat an uncertain write. Recheck the board and the available transitions after saving. Report missing access or an order discrepancy once and continue eligible work. After an uncertain save, keep a per-board pending marker across reloads and make subsequent checks read-only for that operation until Jira confirms the result. A marker alone grants no authority to edit.
