# v3.5 Autonomous Phase Workflow

Date: 2026-05-24
Status: trial workflow

## Purpose

Reduce conversational oversight during Plainville Transparency v3.5 work without weakening review, safety, or product judgment.

The goal is not full autonomy. The goal is fewer interruptions inside already-approved, low-risk implementation lanes.

## Core Flow

```text
user gives goal
-> agent reads vault and repo context
-> agent inspects current repo state
-> agent proposes a short phase plan
-> user approves the phase boundary
-> agent executes safe slices autonomously
-> agent verifies after each slice
-> agent stops only at defined approval gates
-> agent leaves project-local evidence and vault/session residue
```

## Pre-Approved Actions

After the user approves a phase boundary, Codex may proceed without asking for every substep when the action stays inside the approved scope.

Allowed:

- read vault context and repo files
- inspect database schema, local logs, status output, and generated artifacts
- add or update tests
- implement narrow code changes that match the approved phase
- run read-only status commands
- run local tests, lint, dry-runs, and preview commands
- create or update project-local verification artifacts under `docs/`
- update README or project-local docs when the change is factual and scoped
- update the civic transparency `AI-CONTEXT.md` when durable project status changes
- create a vault inbox/session drop at a meaningful boundary

## Stop And Ask

Codex must stop before:

- touching secrets, credentials, OAuth, SMTP, API keys, or account settings
- running live external service calls unless the user explicitly approved that kind of run
- sending emails, alerts, public posts, or public deployments
- changing scheduled tasks or unattended automation
- deleting, moving, or rewriting large data sets
- changing product scope or user-facing alert/digest policy
- altering source priority bodies or monitored boards
- making expensive API calls or broad backfills
- changing backup/security-sensitive behavior
- committing to Git or configuring a remote
- making an irreversible or hard-to-review change

## Verification Requirements

Each implementation slice should end with the strongest practical evidence for that slice.

Default checks:

```powershell
uv run python -m unittest discover -s tests
uv run ruff check .
uv run python -m pipeline.status --json
```

Use additional checks when relevant:

- scraper dry-run or source-check command
- digest dry-run
- KP alert dry-run
- summarizer dry-run
- local site render or browser check
- database row counts before and after
- generated email/HTML preview
- verification note under `docs/`

Do not claim the phase is complete unless the verification artifact says what was run and what changed.

## Required Artifact Pattern

For meaningful slices, create or update:

```text
docs/verification-<short-topic>-YYYY-MM-DD.md
```

Include:

- goal
- files changed
- commands run
- important output or counts
- behavior intentionally unchanged
- known limitations
- next safest step

## Stop Conditions

Stop the autonomous phase and report back if:

- a verification command fails
- behavior differs from the approved phase plan
- live data, external services, credentials, or scheduler behavior becomes necessary
- repo state contradicts the vault/project context
- the next step is a product judgment rather than implementation
- the change would expand scope beyond the approved boundary
- the agent is compensating for uncertainty with broad refactoring

## Vault And Session Drop Rules

Create a project-local artifact first when evidence belongs with the code.

Then create a vault inbox/session drop when:

- a phase finishes
- a blocker appears
- live verification establishes a new known state
- the durable next step changes
- `AI-CONTEXT.md` or `VAULT-INDEX.md` needs to reflect new project status
- the session is likely to pause

The drop should point to the project-local artifact rather than repeating all evidence.

## LangGraph Watch Trigger

Do not add LangGraph or another orchestration framework yet.

LangGraph becomes worth a bounded experiment if this workflow repeats and still has too much coordination friction because it needs:

- explicit state across phase steps
- gated transitions
- retry paths after verification failures
- reusable approval boundaries
- reusable orchestration across multiple projects
- a durable run log separate from chat

Current status:

```text
Use this document manually first. If it reduces oversight but still feels too conversational, revisit LangGraph as an earned harness improvement.
```

