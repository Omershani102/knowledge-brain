# Maintenance spec: keeping the articles up to date

**Status:** product spec approved (2026-12-06). Technical spec approved (2026-12-06), see "Technical spec" at the end. Tests: code tests approved (2026-12-06); the answer key is approved for CHG-001 and CHG-002, open for CHG-003 and CHG-004. Questions 3 and 6 closed on 2026-12-07 (M-26, D-23); its tests Block-1 to Block-6 were approved and pass. M-28 and M-29 added 2026-12-07 (D-27), tests Block-7, Block-8, NotRel-1, NotRel-2. Question 4 closed on 2026-12-08 (D-30): learning requirements M-30 to M-35 written; learning now has its own spec, `src/knowledge_brain/maintenance/learning/spec.md`.

The order for this part: product spec → technical spec → tests → code. Each step is approved by the user before the next one starts. The users, overview and entities are in `docs/product-spec.md`; read it first.

**MVP first.** The first build covers what the brief requires. Ideas beyond the brief are kept in the "Later" list at the end, which also feeds "areas to improve" in the README. Requirement IDs are stable: a requirement moved to Later keeps its ID and points to its Later entry.

## Scope

The write side of the system: everything that changes the articles.
- Loading the initial articles.
- Receiving product changes (automatic feed and manual entry).
- Finding the affected articles and drafting proposals.
- Reviewing proposals, and manual edits.
- Versions and conflicts.
- Learning from review feedback: specified in `src/knowledge_brain/maintenance/learning/spec.md`.
- The contract with the read side: what the support agent is allowed to see.

This spec defines the operations and their behaviour. The screens that call them (library, editor, review queue) are specified in the reviewer-UI spec. The support agent is in its own spec.

## Requirements

Each requirement has an ID, so every test can name the requirement it proves.

### Load

- **M-1:** On first start, the 30 articles from `data/taskflow-kb-articles.json` are loaded as version 1 and are live, with no manual step. Starting again does not duplicate them, and does not overwrite articles changed since.

### Receive changes

- **M-2:** A scheduled job reads a mock release-notes feed built from `data/taskflow-product-changes.csv`, as if release notes were being posted to a channel. New changes are picked up with no button click. The mock feed releases one change at a time, in `published_at` order (CHG-001, CHG-002, CHG-004, CHG-003), at a configurable interval, as a real channel would.
- **M-3:** No change is processed twice: not if the feed returns it again, not after a restart, not if two runs overlap.
- **M-4:** An enablement team member can describe a change in a form with the same fields as a feed change, all required: title, type (update, new feature, deprecation), plans affected, and a free-text description (e.g. "Guests can now comment on boards on the Pro plan"). The system assigns an ID of its own (e.g. `MAN-001`) and the time it was sent. It then goes through the same flow as a feed change.
- **M-5:** A change is either fully processed (all its proposals exist) or not at all. If processing fails, the change is marked failed, the reviewer sees that, and it can be retried.

### Find articles and propose

- **M-6:** For each change, the system finds the affected articles. The release notes don't name them.
- **M-7:** For each affected article, the system proposes one of:
  - **Update:** the article is now partly wrong. The proposal shows exactly what changes.
  - **Archive:** the article is no longer true. Archive only, never a hard delete: an archive can be undone, a delete cannot.
- **M-8:** If the change isn't covered anywhere yet (the brief's wording), the system proposes a new article, fully written. This can happen alongside updates to other articles: e.g. CHG-002 makes two automation articles wrong ("no run history") and also needs an article explaining the new Run History.
- **M-27:** A new article states only what the change says. What a help article would normally cover but the change doesn't say (e.g. who may set it up, how to turn it off) is never filled in by guessing: it is listed with the proposal as open questions for the reviewer, who finds the answers and adds them by editing before accepting (D-25).
- **M-25:** Only articles that are not archived are considered. A change never proposes to restore an archived article (see L-6).
- **M-9:** Every proposal states why it was made and which change triggered it.
- **M-26:** An article never has two pending proposals. If a change needs to update or archive an article that already has a pending proposal from another change, the whole change waits: no proposal of it is saved (M-5), and it is marked blocked. The reviewer sees which articles and which proposals block it, with links. Once all of those are accepted or rejected, the reviewer retries the change, and it is processed against the articles as they are then. A new-article proposal blocks nothing, and an article the change leaves untouched doesn't block it. Example: CHG-004 corrects CHG-001; while CHG-001's proposals wait, CHG-004 is blocked; after they are accepted, CHG-004 is drafted on articles that already say 1,000 and 50,000.
- **M-28:** Blocking is shown where the reviewer works, in both directions. A blocked change shows the proposals it waits for, with links. A pending proposal that blocks other changes says so ("1 change waits for this proposal: CHG-003"), so the reviewer handles it first. Blocked changes are listed at the top of the review queue. Once none of a blocked change's blockers is still pending, it is shown as ready: "CHG-003 is no longer blocked", with two actions, Retry (M-26) or Not relevant (M-29). Blocking can chain through one article (CHG-003 waited on CHG-001, then on CHG-004), so a change can be ready, retried and blocked again.
- **M-29:** A blocked or failed change can be marked Not relevant, with an optional reason: no model call, no proposals, and it leaves the queue. For when an accepted proposal already did what the change asked (e.g. CHG-001 was edited to 1,500 before accepting, so CHG-004 has nothing left to do), or the change itself is worded wrong; then a corrected change is sent through the manual form (M-4). The change's own text is never edited: it is the record of what was published.
- **M-10:** Moved to Later (L-1).

### Review

- **M-11:** Pending proposals are grouped under the change that triggered them. Each one shows a before/after diff, its reason, and its change; a new article also shows its open questions (M-27).
- **M-12:** For each proposal, the reviewer can accept, edit then accept, or reject, optionally with a reason.
- **M-13:** An accepted proposal goes live immediately: the next answer from the support agent uses it. The article's content and its search index are updated together, as one step, so the agent never finds the article by its old text or reads text its search doesn't know about. (This absorbs the former M-22.)
- **M-14:** If the article changed after the proposal was drafted, or was archived, the proposal is shown as outdated and cannot be accepted as is. Nothing is silently overwritten. On accept, the system checks that the article is still at the version the proposal was drafted on and still not archived.

### Manual edit

- **M-15:** An enablement team member can edit by hand any article that has no pending proposal. Saving creates a new version that is live immediately.
- **M-16:** An enablement team member can archive by hand any article that has no pending proposal.
- **M-24:** An article with a pending proposal is locked for manual edit and manual archive. The editor shows that a proposal is pending and links to it. To change the article, the reviewer first accepts, edits-and-accepts, or rejects the proposal.

### Versions

- **M-17:** Every content change creates a new version. Old versions are kept and never changed.
- **M-18:** An enablement team member can see every version of an article: when, by whom and how each was made, and what changed from the one before. (Back from Later, L-2, approved by the user 2026-12-08, D-37; screens U-19 and U-20. Restoring an earlier version was built, then withdrawn by the user the same day: screens spec UL-10.)

### Learning from feedback

Moved to `src/knowledge_brain/maintenance/learning/spec.md` (M-19, M-20, and M-36 to M-44 since D-38; M-30 to M-35 were withdrawn). Required by the brief, so not in Later.

### The contract with the read side

- **M-21:** The support agent sees only the live version of articles that are not archived. Drafts and proposals are never visible to it.
- **M-22:** Merged into M-13.
- **M-23:** Questions the support agent could not answer (gaps) are listed for the enablement team, each with the question, when it was asked, and why it was declined (not covered, or not verified: src/knowledge_brain/support_agent/spec.md A-3, A-4).

## Flows

**Initial load:** start → if the store is empty, load the 30 articles as version 1, live.

**Change from the feed:**
1. The scheduled job reads the feed.
2. Changes already received are skipped.
3. Each new change is recorded and processed: find affected articles → draft proposals → save the proposals and mark the change processed, together.
   - **If an article it must change already has a pending proposal:** nothing is saved and the change is marked blocked, naming the proposals in the way (M-26).
4. The proposals wait in the review queue.
5. **A blocked change:** once its blocking proposals are accepted or rejected, the reviewer retries it and it goes through step 3 again.

**Manual change:** the team member fills in the change form → it is recorded as a change → same as steps 3 and 4 above.

**Review:**
1. The reviewer opens a change and sees its proposals.
2. For each proposal: accept, edit and accept, or reject with an optional reason.
3. On accept, the system checks that the article is still at the version the proposal was drafted on, and not archived.
   - **Still current:** a new version is created and goes live (content and search index together), and the proposal is marked accepted.
   - **Changed since:** the proposal is marked outdated and nothing is written.

**Manual edit:** if the article has a pending proposal, editing is blocked and the editor links to the proposal. Otherwise: the team member edits and saves → a new version goes live.

**Archive:** by an accepted proposal, or by hand when the article has no pending proposal → the article is hidden from the support agent.

**Learning:** see `src/knowledge_brain/maintenance/learning/spec.md`.

## Rules

- **Only a human puts content live.** The model only proposes. Nothing goes live without an accept or a manual edit.
- **A change is processed once.**
- **A proposal is accepted only against the version it was drafted on.**
- **An article with a pending proposal is locked for manual edit and manual archive, and for other changes' proposals** (M-24, M-26).
- **Versions are never changed or deleted.**
- **Every proposal points to a change and has a reason.**
- **A failed model call is a state, not a crash.** The change or proposal shows "failed, retry", with no internal details.

## Out of scope

- **Logins and permissions:** "who" is a name typed in or a fixed user.
- **Several reviewers working on the same proposal at the same time.**
- **A real Slack or channel integration:** the feed is a mock.
- **Hard delete of articles:** archive only.
- **Notifications** to reviewers.

## Later (beyond the MVP)

Ideas discussed and deferred, with the reason. They feed "areas to improve" in the README.
- **L-1 (was M-10):** A change that affects no article is still marked processed, with the reason, so the reviewer sees it was handled and not lost. Deferred: not in the brief.
- **L-2:** Viewing the history moved back into scope as M-18 (2026-12-08, D-37). Restoring an earlier version stays for later (screens spec UL-10).
- **L-3:** Retry a blocked change automatically once its blocking proposals are resolved, instead of by the reviewer's click (M-26). Deferred: the click is enough for the MVP, and it needs no background work.
- **L-7:** "Answer and redraft" for a new article: the reviewer answers its open questions and the model writes the article again with them (M-27). Deferred: a new flow and states beyond the brief; editing before accepting covers it for now.
- **L-4:** A "write an article about this" button next to each gap, creating a new-article proposal through the manual-change flow. Deferred: not in the brief.
- **L-5:** Scan for already-outdated articles at load time (the brief says some may be). Deferred: the brief asks only to react to changes, and the feed's changes surface most of them.
- **L-6:** A change can propose to restore an archived article (e.g. a removed feature comes back), as a fourth proposal type. Deferred: not in the brief, and none of the 4 changes needs it.
- **L-8 to L-13:** in `src/knowledge_brain/maintenance/learning/spec.md`.

## Open questions

The original questions keep their numbers so earlier notes still match.

### Closed (2026-12-06, recorded in `docs/design.md`)

- **2. Manual changes:** a form with the same fields as a feed change, all required; no model extraction (M-4, D-6).
- **5. Archived articles:** a change never proposes to restore one; deferred to L-6 (M-25, D-7).
- **7. The feed:** one change at a time, in `published_at` order, at a configurable interval (M-2, D-5).
- **9. New article alongside updates:** yes, using the brief's wording "the change isn't covered anywhere yet" (M-8, D-8).

### Closed in the technical spec (2026-12-06)

- **1. Finding affected articles:** search narrows to K candidates, then a model decides per candidate. The exact search method (semantic, keyword, or both) is chosen by the retrieval check. See "Technical spec" (T-2, T-3).
- **8. Storage:** Postgres with pgvector, in Docker. See T-1.

### Closed (2026-12-08, recorded in `docs/design.md` as D-30)

- **4. Learning approach:** rules the model writes from rejects with a reason and from edits, saved and active at once, with a notice to edit or delete. Only the relevant rules are given to the model, and a new rule is checked against similar ones (M-30 to M-35). Examples from past decisions are the scale path (L-8). Specified in `src/knowledge_brain/maintenance/learning/spec.md`. Superseded on 2026-12-08 by D-38: lessons the reviewer teaches, tidied by a model call, all of them in every prompt.

### Closed (2026-12-07, recorded in `docs/design.md` as D-23)

Found in the live run of stage 3: CHG-004 was drafted against articles still at 250 while CHG-001's proposals waited, giving two conflicting proposals per article, and the model, not knowing CHG-001, left Pro at 25,000 in three of them.
- **6. One article, two changes:** the second change waits. The whole change is blocked until the pending proposals on its articles are accepted or rejected, then the reviewer retries it (M-26).
- **3. Outdated proposals:** reject only. With M-26 and M-24 a proposal can't become outdated in the normal flow; the version check (M-14) stays as a guard, and an outdated proposal can only be rejected.

# Technical spec

How the requirements above are built. Every choice here is recorded with its options and reason in `docs/design.md` (D-9 to D-14). The reviewer-UI screens and the support agent have their own specs; this part defines the data and the operations they call.

## T-1: Storage (D-9)

- **Postgres 17 with the pgvector extension,** run with Docker Compose from the image `pgvector/pgvector:pg17`. `docker compose up` starts two services: `db` (Postgres) and `app` (our Python code). During development the code runs on the host with `uv`, against the `db` container.
- **Why it serves the rules:** one transaction gives "all or nothing" (M-5, M-13); a primary key gives "never twice" (M-3); row locks make the version check safe (M-14, M-24); several writers (the feed job and the reviewer) work at the same time without "database is locked" errors.
- **Secrets:** `ANTHROPIC_API_KEY`, `VOYAGE_API_KEY` and the database URL come from `.env` through the one config module.

### Tables (a sketch; column types are the code chat's call, names and meanings are fixed)

- **`articles`:** `id` (e.g. `kb-024`, primary key), `url` (the help-center link the support agent cites; empty for a new article), `live_version` (int), `archived` (bool), `archived_at`, `archived_by`.
- **`article_versions`:** `article_id`, `version` (primary key together), `title`, `category`, `tags`, `body`, `embedding` (pgvector), `search_text` (Postgres full-text vector), `created_at`, `created_by`, `source` (`seed`, `proposal`, `manual`), `proposal_id` (when the source is a proposal). Rows are never updated or deleted (M-17).
- **`changes`:** `id` (`CHG-001` or `MAN-001`, primary key), `source` (`channel`, `manual`), `published_at`, `title`, `change_type` (`update`, `new_feature`, `deprecation`), `plans_affected`, `description`, `status` (`received`, `processing`, `processed`, `failed`, `blocked`, `not_relevant`), `received_at`, `processed_at`, `error_summary` (a fixed, user-safe text; details go to the log only), `blocked_by` (the IDs of the pending proposals that block the change, M-26; empty otherwise), `closed_by`, `closed_at`, `closed_reason` (who marked it Not relevant, when and why, M-29).
- **`proposals`:** `id`, `change_id`, `article_id` (empty for a new article), `kind` (`update`, `archive`, `new`), `base_version` (empty for a new article), `edits` (for `update`: a list of `{find, replace}`), `new_article` (for `new`: title, category, tags, body), `open_questions` (for `new`: what the change doesn't say, M-27; may be empty), `reason`, `status` (`pending`, `accepted`, `rejected`, `outdated`), `decided_by`, `decided_at`, `decision_reason`, `final_edits` or `final_article` (what the reviewer accepted, when they edited first).
- **`gaps`:** `id`, `question`, `reason` (`not_covered` or `not_verified`, src/knowledge_brain/support_agent/spec.md T-5), `asked_at` (M-23).
- **`model_calls`:** every model and embedding call: `step`, `change_id`, `model`, input, output, tokens, cost, latency, `ok`. ("See first" rule in the root `CLAUDE.md`.)

### What the support agent reads (M-21)

Only the live version of articles that are not archived: `articles` joined to `article_versions` on `version = live_version`, where `archived` is false. The agent's code reads through this one query (a view or a function), never the tables directly.

## T-2: Finding affected articles (D-10)

- **Two steps:** search narrows the live, non-archived articles (M-25) to the top **K** candidates, then a model decides on each (T-3, step 3).
- **K = 10** to start, a setting. Lowered if the retrieval check shows the right articles are always in a smaller top.
- **No chunking.** One embedding per article version. Articles are 95 to 173 words (median about 120), already the size of a typical chunk, and the drafting step needs the whole article anyway.
- **The search method is decided by measurement, not now.** Both are built: semantic (pgvector, cosine) and keyword (Postgres full text, important for renames such as "Classic Gantt"). The retrieval check runs each, and their combination, against hand-labeled expected articles for the 4 changes (written in the Tests step). The chosen method and its numbers go into `docs/design.md`.
- **The query text** is the change's title and description.

## T-3: Processing a change (D-11)

Code runs the steps; the model makes two narrow decisions inside them.

1. **Record.** Insert the change with status `received`. If its ID already exists, do nothing (M-3).
2. **Claim.** Set status `received` → `processing` in one statement that only succeeds if the status is still `received`. Only the run that succeeds continues, so two overlapping runs never process the same change (M-3).
3. **Search.** Get K candidates (T-2).
4. **Decide (model call 1, one per change).** Input: the change and the K candidates (full text and ID). Output, as structured JSON: for each candidate, `evidence` (the article's own sentences the change makes false, copied exactly), `reason` and `action` (`update`, `archive`, `none`), in that order so the model reasons before it labels; and `needs_new_article` (true when the change isn't covered anywhere yet, M-8) with its reason. Code then checks the answer: exactly one decision per candidate, no unknown IDs, and evidence for every `update` or `archive`. The quotes are not matched against the article: the draft's `find` must match exactly (step 6), which guards the same thing where it matters (D-21). A failed check fails the step, like a reply that doesn't match the schema.
4b. **Check for pending proposals (M-26, D-23).** For every article the decision marks `update` or `archive`, look for a `pending` proposal from another change. If there is any, stop: save nothing, set the change to `blocked` with `blocked_by` = those proposals' IDs, and make no draft call. `none` decisions and a new article are not checked. The check runs after deciding because only the decision says which articles the change touches; it costs the one decide call.
5. **Draft (model call 2, one per article to update, plus one for a new article).**
   - **Update:** input: the change, the full article, and the evidence and reason from step 4 (D-22: the model starts from those sentences and still fixes any other the change makes wrong). Output: a list of `{find, replace}` edits and a reason (D-12). An empty list of edits is a failure of the step.
   - **New article:** input: the change, and the titles and categories of existing articles (to match their style and avoid overlap). Output: title, category (one of the 5 existing), tags, body in Markdown, and open questions: what such an article would normally cover that the change doesn't state (M-27, D-25). The body uses only the change's facts.
   - **Archive:** no draft call; the reason from step 4 is used.
6. **Validate.** Each `find` must appear exactly once in the base version's body, and edits must not overlap. Otherwise the step fails.
7. **Save, together.** In one transaction: lock the rows of the articles to update or archive, run the check of step 4b again (a proposal may have appeared during the model calls; if so, the change becomes `blocked` and nothing is saved), insert all proposals (`pending`, with `base_version` = the article's live version) and set the change to `processed`. If anything in steps 3 to 7 fails, nothing is saved and the change is set to `failed` with a fixed error summary (M-5). "Retry" sets it back to `processing` and runs steps 3 to 7 again.
8. **Retry a blocked change.** Allowed only when none of its `blocked_by` proposals is still `pending`; otherwise refused with no model call, and the reviewer is shown which ones still wait. When allowed: clear `blocked_by`, set `blocked` → `processing` in one statement (like the claim in step 2), and run steps 3 to 7. Search and the decision run again, because the articles have changed.
9. **Not relevant (M-29).** In one statement, `blocked` or `failed` → `not_relevant`, with `closed_by`, `closed_at` and the optional `closed_reason`; refused from any other status. Nothing else is written and no model is called.
10. **What the reviewer UI reads (M-28).** `blocked_changes()`: every blocked change with its blocking proposals (ID, article, change) and `ready` = none of them still pending. `changes_waiting_for(proposal_id)`: the blocked changes that list this proposal in `blocked_by`. Both read the tables only.

## T-4: Edit format (D-12)

- An update proposal is a list of `{find, replace}` pairs on the base version's body, never a full rewrite. Code applies them; every other character stays identical, so the diff shows exactly what changes.
- The before/after diff is computed when shown, from the base version and the edits (product-spec decision: the diff is not stored).
- Edit-then-accept: the reviewer edits the resulting text; the accepted text is stored as the new version.

## T-5: Accept, manual edit, archive (M-13, M-14, M-15, M-16, M-24)

- **Accept an update or new article:** first compute the new body and its embedding (a Voyage call, outside the transaction). Then in one transaction: lock the article row; if `live_version` ≠ `base_version` or the article is archived, mark the proposal `outdated` and stop; otherwise insert the new version (with its embedding and search text), set `live_version`, mark the proposal `accepted`. A new article gets the next free ID (`kb-031`, ...) and version 1. If the embedding call fails, nothing is written and the reviewer sees "accept failed, retry".
- **Accept an archive:** the same check and lock, then set `archived` and mark the proposal `accepted`.
- **Manual edit or archive:** in one transaction, lock the article row and check there is no `pending` proposal on it (M-24). If there is, refuse and return the proposal's ID. Otherwise as above, with `source = manual`.

## T-6: The release-notes channel and its listener (M-2, D-13)

- **The channel** (`release_notes_channel.py`, endpoint `GET /release-notes`) is a mock changelog inside the app. It returns the changes "published so far": the CSV sorted by `published_at`, where change *i* (0-based) is published at app start + *i* × `RELEASE_NOTES_INTERVAL_SECONDS` (default 60).
- **The listener** (`channel_listener.py`) runs in the app process and checks that endpoint every `CHANNEL_CHECK_SECONDS` (default 30). It knows only the URL (`release_notes_url`) and the change format, not the four changes, so a real channel needs only a new URL. It runs T-3 step 1 for each change returned, then processes the new ones. After a restart the channel's clock starts again, and changes already recorded are skipped (M-3).

## T-7: Initial load (M-1)

On startup, if `articles` is empty: read `data/taskflow-kb-articles.json`, embed all 30 articles (title and body together, one batched Voyage call; accept and manual edit embed new versions the same way), and insert each article with version 1, `source = seed`, in one transaction. If the table is not empty, do nothing, so later edits are never overwritten.

## T-8: Models per task (D-14)

- **Decide (T-3 step 4):** `claude-haiku-5-5`.
- **Draft (T-3 step 5):** `claude-haiku-5-5`.
- **Embeddings:** Voyage, the same model and 1,024 dimensions as `../self project` (its decision 13); the exact model ID is read from there.
- **Rule:** a task moves to `claude-sonnet-5-5` only if Haiku fails its bar in measurement (the retrieval-plus-decision check for step 4; a human read of the drafts for step 5), and the numbers are recorded.
- **Both model calls return structured JSON** checked against a schema; a reply that doesn't match is a failure of that step (T-3 step 7), not a crash.

# Tests

Written before the code. Each test names the requirement it proves. Two kinds:
- **Code tests** (pytest): check that the code does the right thing with a given model answer. They use a fake model and a fake embedder (functions with the same signature that return a fixed answer, or fail on purpose), and a real Postgres test database. Free, fast, and always the same result.
- **The answer key:** what the real search and model should find for each of the 4 changes. Used by the retrieval check (search only, no model) and the proposal check (search plus the decide call). It measures quality, not code.

## Code tests

### Load and receive changes

- **Load-1 (M-1):** on an empty database, startup loads 30 articles, each at version 1, live, not archived.
- **Load-2 (M-1):** a second startup leaves 30 articles, not 60.
- **Load-3 (M-1):** after a manual edit, a restart keeps the edit; the JSON file does not overwrite it.
- **Recv-1 (M-3):** the feed returns CHG-001 again; it is not processed again and no proposals are duplicated.
- **Recv-2 (M-3):** two runs try to process the same change at the same time; exactly one claims it.
- **Recv-3 (M-2):** the mock feed releases changes in `published_at` order: CHG-001, CHG-002, CHG-004, CHG-003, one per interval.
- **Recv-4 (M-4):** a manual change form is recorded as `MAN-001` with the time it was sent, and goes through the same processing.
- **Recv-5 (M-4):** a manual change with a missing field is refused with a clear message, and nothing is recorded.
- **Recv-6 (M-5):** the fake model fails on the second call; no proposal is saved, the change is `failed`, and "retry" processes it fully.

### Creating proposals (fake model)

- **Prop-1 (M-7, M-9):** the model says "update" with edits; an update proposal is saved, pointing to its change, with the reason and `base_version` = the live version.
- **Prop-2 (M-7, M-9):** the model says "archive"; an archive proposal is saved with its reason and no text.
- **Prop-3 (M-6):** the model says "none" for an article; no proposal is saved for it.
- **Prop-4 (M-8):** the model says a new article is needed; a new-article proposal is saved with title, category, tags and body.
- **Prop-5 (M-8, M-11):** the model says "update" for two articles and "new article"; three proposals are saved under the same change.
- **Prop-6 (M-5, T-3):** an edit's `find` text is not in the article; the change fails and nothing is saved.
- **Prop-7 (M-5, T-3):** an edit's `find` text appears twice in the article; the change fails and nothing is saved.
- **Prop-8 (M-5):** the model returns JSON that doesn't match the schema; the change fails, with no crash.
- **Prop-9 (M-25):** an archived article that closely matches the change is never among the candidates.
- **Prop-10 (core rule):** when processing fails, the stored and shown error is the fixed text, with no internal details or secrets.
- **Prop-11 (T-4):** applying `{find, replace}` edits to a body changes only the found text; every other character is identical.
- **Prop-12 (M-27):** the model returns a new article with two open questions; the proposal is saved with both, in order; with none, it is saved with an empty list.

### A change that hits an article already waiting for review (fake model)

- **Block-1 (M-26):** kb-024 has a pending proposal from CHG-001; CHG-004's decision says update kb-024. No proposal is saved, no draft call is made, the change is `blocked`, and `blocked_by` holds CHG-001's proposal.
- **Block-2 (M-26, M-5):** a change updates kb-023 and kb-024, and only kb-024 has a pending proposal. Nothing is saved for kb-023 either.
- **Block-3 (M-26):** a `none` decision on an article with a pending proposal, and a new-article proposal, don't block; the change is `processed`.
- **Block-4 (M-26):** a pending proposal on kb-024 appears between the decide call and the save; the save blocks the change and saves nothing.
- **Block-5 (M-26):** retrying a blocked change while its blocking proposal is still pending is refused, with no model call, and the change stays `blocked`.
- **Block-6 (M-26):** after the blocking proposal is accepted, retry processes the change; its proposal's `base_version` is the new live version.
- **Block-7 (M-28):** `blocked_changes()` lists a blocked change with its blocking proposal (ID, article, change) and `ready` false; after that proposal is rejected, `ready` is true.
- **Block-8 (M-28):** `changes_waiting_for(proposal_id)` returns the changes blocked by that proposal, and nothing for a proposal that blocks nothing.
- **NotRel-1 (M-29):** a blocked change marked Not relevant becomes `not_relevant` with who, when and the reason, with no model call; it is no longer in `blocked_changes()`, and Retry on it is refused.
- **NotRel-2 (M-29):** a processed change can't be marked Not relevant; nothing changes.

### Review (no model; fake embedder)

- **Rev-1 (M-12, M-13):** accept an update on version 3; version 4 is created with the edits and is live; the proposal is `accepted`, with who and when.
- **Rev-2 (M-12):** edit-then-accept; version 4 is the reviewer's text, not the model's.
- **Rev-3 (M-12):** reject with a reason; the article doesn't change; the proposal is `rejected` with the reason.
- **Rev-4 (M-12):** reject without a reason works.
- **Rev-5 (M-7, M-13):** accept an archive; the article is archived and its content versions don't change.
- **Rev-6 (M-8, M-13):** accept a new article; it gets the next free ID (`kb-031`), version 1, live.
- **Rev-7 (M-13):** after an accept, a search for a word only in the new text finds the article, and a word only in the removed text no longer finds it.
- **Rev-8 (M-14):** a proposal drafted on version 3, accepted when the article is at version 4; the proposal becomes `outdated` and no version 5 is written.
- **Rev-9 (M-14):** an update proposal on an article archived since; accepting it marks it `outdated` and writes nothing.
- **Rev-10 (M-14):** two proposals on one article, accepted at the same time; exactly one is accepted and the other becomes `outdated`.
- **Rev-11 (M-12):** accepting a proposal that is already accepted or rejected is refused and changes nothing.
- **Rev-12 (M-13, core rule):** the embedder fails during an accept; no version is written, the proposal stays `pending`, and the result is "accept failed, retry".

### Manual edit, versions, and the read side

- **Man-1 (M-15):** a manual edit on an article with no pending proposal creates a new live version, marked manual, with who.
- **Man-2 (M-24):** a manual edit on an article with a pending proposal is refused, returns the blocking proposal's ID, and changes nothing.
- **Man-3 (M-16, M-24):** a manual archive on an article with a pending proposal is refused.
- **Man-4 (M-24):** after that proposal is accepted or rejected, the manual edit works.
- **Ver-1 (M-17):** after several edits and accepts, every earlier version is unchanged.
- **Ver-2 (M-17):** versions are numbered 1, 2, 3 with no gaps, and exactly one is live.
- **Read-1 (M-21):** with versions 1 to 3, the read side sees only version 3.
- **Read-2 (M-21):** an archived article appears neither in search nor in reads.
- **Read-3 (M-21):** a word that appears only in a pending proposal finds nothing on the read side.
- **Gap-1 (M-23):** a reported gap is listed with its question, reason and time.

## The answer key (real search and model)

How it is scored:
- **Retrieval check (no model, M-6):** every "must update" or "must archive" article is among the K candidates.
- **Decision check (M-6, M-7, M-8):** the decide call marks each "must" article with the right action, marks each "must not touch" article `none`, and asks for a new article exactly when the key says so.
- **Gray articles** are not counted either way: a proposal on one is not an error, and missing it is not an error.
- A person reads every failure before it is counted (root `CLAUDE.md`).

### CHG-001: higher monthly automation limits (approved)

- **Must update (old numbers 250 / 25,000):** kb-023 (Automation recipes), kb-024 (Automation actions and monthly limits), kb-025 (What happens when you reach your automation limit), kb-028 (Integrations overview), kb-030 (Plans and pricing).
- **Must not touch (same topic, no numbers):** kb-021 (Introduction to automations), kb-026 (Troubleshoot automations that didn't run), kb-027 (Automations FAQ).
- **New article:** no.

### CHG-002: Automation Run History (approved)

- **Must update (say the feature doesn't exist):** kb-026 ("TaskFlow doesn't keep a history of automation runs"), kb-027 ("Can I see a list of every time an automation ran? Not at the moment.").
- **New article:** yes. No article explains how to open and use Run History.
- **Gray:** kb-013 (Board activity log: still true, could point to Run History), kb-030 (Plans and pricing: could list retention per plan).
- **Must not touch:** kb-021 (Introduction to automations), kb-022 (Create a custom automation).

### CHG-003: Classic Gantt retired, dependencies move to Timeline (open)

- **Proposed, not yet approved:**
  - **Must update:** kb-018 (Timeline view: "doesn't show dependencies"), kb-020 (Set dependencies: "can only be set and viewed in the Classic Gantt view"), kb-015 (Board views overview: lists Classic Gantt with dependencies), kb-030 (Plans and pricing: Pro "Classic Gantt view with dependencies").
  - **Must not touch:** kb-005 (Add and manage columns: the Dependency column is still Pro and Enterprise), kb-014 (Subitems: still not shown in Timeline or Gantt).
  - **New article:** no.
- **Open decision, kb-019 (Using the Classic Gantt view):** the retirement date is 2027-01-15 and "today" is 2026-12-06, so the view still exists. Recommended: "update with a retirement notice" is correct and "archive now" counts as wrong, because archiving would hide true, still-useful facts (e.g. PDF export, not yet in Timeline) for six weeks.

### CHG-004: correction to CHG-001's Standard limit (open)

CHG-004 says the Standard limit becomes 1,500, not 1,000, and Pro's 50,000 is unchanged. By M-26 it is never drafted while CHG-001's proposals wait (that is a code test, Block-1), so its key assumes CHG-001's proposals were accepted first and the articles say 1,000 / 50,000.
- **Proposed, not yet approved:**
  - **Must update (Standard 1,000 → 1,500; Pro stays 50,000):** kb-023, kb-024, kb-025, kb-028, kb-030, the same articles as CHG-001.
  - **Must not touch:** kb-021, kb-026, kb-027.
  - **New article:** no.
