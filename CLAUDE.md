# Knowledge Brain

A system that answers support questions from TaskFlow's help-center articles, with citations, and keeps those articles up to date as the product changes: a change arrives → the system proposes edits → a person reviews → answers come from the latest approved version.

- **What and why:** `src/knowledge_brain/spec.md`, the main spec (the brief in short, users, overview, entities). Read it first.
- **The data:** `data/taskflow-kb-articles.json` (30 articles) and `data/taskflow-product-changes.csv` (4 release notes).
- **Deliverables:** a git repo, a one-page README, 15 eval questions with a script that runs them.

## Architecture

- **Two sides in one app:** a write side (maintenance: changes, proposals, review, versions) and a read side (the support agent). They meet only at the live articles; the agent never sees drafts. The separation is logical, not separate services.
- **Both sides are workflows, not agent loops:** code runs the steps, and the model makes narrow decisions inside them. The steps are known in advance, so code can check every model answer before it is used.
- **Code layout** (`src/knowledge_brain/`): `core/` (config, database, the model clients in `models.py`, and the live articles with their search), `maintenance/` (write side), `support_agent/` (read side), `app/` (endpoints and the built screens; the React source is in `web/`). `tests/test_boundaries.py` enforces who may import whom.

## Topics

Each topic has a `spec.md` (product spec, technical spec, tests) and a short `CLAUDE.md` (what it owns, its rules, how to run its tests) next to its code, so the folder's `CLAUDE.md` loads when its code is edited.
- `src/knowledge_brain/maintenance/`: the write side.
- `src/knowledge_brain/maintenance/learning/`: lessons from the reviewer's feedback, given to the model on every proposal.
- `src/knowledge_brain/support_agent/`: the read side.
- `src/knowledge_brain/app/`: the endpoints and the screens.

## The method (spec-first)

Every topic goes through four steps, in order, each approved before the next starts:
1. **Product spec:** what and why, with no technology. Requirements get IDs (e.g. M-7).
2. **Technical spec:** how, with the options compared and the choice explained.
3. **Tests:** acceptance tests written before the code. Each test names the requirement it proves.
4. **Code.**

- **The spec is the source of truth.** If a requirement changes, the spec changes first, then the code. A spec describes the system as it is, not how it got there.
- **Build bottom-up, and test each layer on its own,** so a wrong answer points to one suspect.
- **See first:** every model call is logged with input, output, tokens, cost and latency.
- **Measure without a model first:** check retrieval before the LLM is involved.
- **The whole loop first:** a simple end-to-end flow beats one polished part.

## Core rules (never broken)

- **Wrong is worse than no answer.** Declining is a tested behaviour, with questions the articles can't answer and questions about things a change made obsolete.
- **The model only proposes.** Nothing goes live without a person's accept or a manual edit.
- **No change is processed twice.**
- **A failed tool or model call is a result, not a crash.** It becomes a clear state in the UI (e.g. "proposal failed, retry"), with no internal details or secrets.
- **Secrets go through one config module only** (`core/config.py`). `.env` is gitignored, `.env.example` is committed, and no secret is ever printed, logged or stored.
- **Choose the model per task,** and write down why in the topic's spec.
- **Evals are written by hand,** each with a known right answer. Code checks decide what code can decide; a person reads every failure before it is counted.

## Rules for every change

- **Areas to improve and things left out** go into the "Later" list of the topic's spec as they come up. They feed the README.
- **Measure before and after a change:** retrieval changes with the retrieval checks, prompt changes with the eval scripts, code changes with the unit tests (`uv run pytest`, free).
- **Ask before anything that costs money:** an eval run with the real model, or a pricier model.
- **One-command run:** `docker compose up`, with the data loaded automatically.
- **Code style:** type hints throughout. Comments explain why, not what. Code, comments and identifiers are in English.
