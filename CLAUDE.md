# Knowledge Brain (monday.com home assignment)

A system that answers support questions from TaskFlow's help-center articles, with citations, and keeps those articles up to date as the product changes: a change arrives → the system proposes edits → a human reviews → answers come from the latest approved version.

- **The brief:** `docs/assignment.md`, our summary of the original page. Checked against the original on 2026-12-06: accurate, but it omits that visual polish matters less than a smooth flow for the enablement team, that every support question goes through the system, that "areas to improve" should show what we'd do next, and that the feed simulates release notes posted to a channel.
- **The data:** `data/taskflow-kb-articles.json` (30 articles) and `data/taskflow-product-changes.csv` (4 release notes).
- **Budget:** 4 to 8 hours of work and a few dollars of model spend.
- **Deliverables:** a git repo, a one-page README, 15 eval questions with a script, and optionally a 3 to 5 minute demo video.

## Where this comes from

An earlier project in `../self project/` (a support agent with RAG over a help center) shares some traits. Reuse its method and lessons, not its code or its choices. Be critical: if there is a better approach for scale or for industry practice, say so. When a past decision matters, look it up in `../self project/docs/design.md`.

## Decided so far

- **Language:** Python. The user must explain and change every line live in the interview.
- **Two sides in one app:** a write side (maintenance: changes, proposals, review, versions) and a read side (the support agent). They meet only at the live articles; the agent never sees drafts. The separation is logical, not separate services.
- **Maintenance is a workflow:** code runs the steps, the model makes narrow decisions inside them.
- **The support agent:** a workflow, not a loop: one search, one model call, code checks every quote (one retry), then an answer or a decline (D-29).
- **The asker is an internal support agent,** not the end customer.
- The reasons, and the decisions about entities, are in `docs/product-spec.md`.

## The method (spec-first)

Every topic goes through four steps, in order, and the user approves each one before the next starts:
1. **Product spec:** what and why, with no technology. Requirements get IDs (e.g. M-7).
2. **Technical spec:** how, with the options compared and the choice explained.
3. **Tests:** acceptance tests written before the code. Each test names the requirement it proves.
4. **Code.**

Then measure, and log the decision.

- **The spec is the source of truth.** If a requirement changes, the spec changes first, then the code.
- **One folder per topic,** with a short `CLAUDE.md` (what the topic owns, its rules, how to run its tests) and a `spec.md` (product spec, technical spec, tests). Keep the folder's `CLAUDE.md` short; it loads whenever files in the folder are touched.
- **This project is managed from one planning chat;** code is written in separate chats from the specs. A spec must be precise enough that a fresh chat builds exactly what was decided, without guessing.
- **Build bottom-up, and test each layer on its own,** so a wrong answer points to one suspect.
- **See first:** log every model call early, with input, output, tokens, cost and latency.
- **Measure without a model first:** check retrieval before the LLM is involved.
- **The whole loop first:** a simple end-to-end flow beats one polished part.

## Topic map

- **Code layout** (`src/knowledge_brain/`, D-28): `core/` (shared infrastructure and the live-articles contract), `maintenance/` (write side), `support_agent/` (read side), `app/` (web app and screens). `tests/test_boundaries.py` enforces who may import whom.

- **Each topic's `spec.md` and short `CLAUDE.md` sit next to its code** (D-35), so the folder's `CLAUDE.md` loads when its code is edited. Progress per stage: `docs/work-plan.md`.
- `docs/product-spec.md`: users, overview and entities, shared by all topics.
- `src/knowledge_brain/maintenance/`: the write side. `spec.md` is approved (product, technical, tests) and built, stages 1 to 4.
- `src/knowledge_brain/maintenance/learning/`: lessons from the reviewer's feedback (part D, D-38): a write-lesson call turns a reject reason or an edit lesson into one lesson (add, replace, none or skip), and every active lesson goes into the proposal prompts. Spec approved and built, stage 7 (done 2026-12-08).
- `src/knowledge_brain/support_agent/`: the read side. `spec.md` is approved and built, stage 5.
- `src/knowledge_brain/app/`: the web app, its endpoints and the screens (review queue, change pages, library, editor, manual change form, gaps, ask conversation); the React front is in `web/`. Spec approved (U-1 to U-22, UT-1 to UT-12, D-32 to D-34, D-37) with its tests (UI-1 to UI-29, UI-33, UI-34, Loop-1); built and tested, Loop-1 included (stage 6, done 2026-12-08).

## Core rules (never broken)

- **Wrong is worse than no answer.** Declining is a tested behaviour, with questions the articles can't answer and questions about things a change made obsolete.
- **The model only proposes.** Nothing goes live without a human accept or a manual edit.
- **No change is processed twice.**
- **A failed tool or model call is a result, not a crash.** It becomes a clear state in the UI (e.g. "proposal failed, retry"), with no internal details or secrets.
- **Secrets go through one config module only.** `.env` is gitignored, `.env.example` is committed, and no secret is ever printed or logged.
- **Choose the model per task,** and write down why.
- **Evals are written by hand,** each with a known right answer. Code checks decide what code can decide; a person reads every failure before it is counted.

## Rules for every change

- **Every design decision goes into `docs/design.md`:** the question, the options, the choice and the reason. It feeds the README and the interview.
- **The stage plan and progress live in `docs/work-plan.md`,** each stage with a "done when" line.
- **Areas to improve and things left out are logged as they come up,** in `docs/design.md`. The brief calls this "extremely important".
- **Measure before and after a change:** retrieval changes with the retrieval check, prompt changes with the eval script, code changes with unit tests.
- **Ask before anything that costs money:** a full eval run, or a pricier model.
- **One-command run** (e.g. `docker compose up`) with the data loaded automatically. Keep it working from the first stage on.
- **Code style:** type hints throughout. Comments explain why, not what. Code, comments and identifiers are in English.
