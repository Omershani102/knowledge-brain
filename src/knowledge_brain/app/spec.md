# Reviewer UI spec: the screens of Knowledge Brain

**Status:** 2026-12-08. Product spec: approved by the user, 2026-12-08 (U-1 to U-18, D-32); U-19 and U-20 (version history, M-18, D-37) approved 2026-12-08, with UT-11 and tests UI-28 and UI-29, built 2026-12-08. U-21 (restore) was built, then withdrawn by the user on 2026-12-08 and moved to Later (UL-10). U-22 (the History screen) approved 2026-12-08, with UT-12 and tests UI-33 and UI-34. Technical spec: approved by the user, 2026-12-08 (UT-1 to UT-10, D-33, D-34). Tests: UI-1 to UI-27 and Loop-1 approved by the user, 2026-12-08. Code: endpoints built 2026-12-08 (UI-1 to UI-27 pass); screens built 2026-12-08 in `web/`; Loop-1 passes 2026-12-08 (`tests/app/test_loop.py`). Stage 6 done.

The order for this part: product spec → technical spec → tests → code, each approved before the next. The users, overview and entities are in `docs/product-spec.md`. The operations these screens call are defined in `src/knowledge_brain/maintenance/spec.md` (review, manual edit, blocking, gaps) and `src/knowledge_brain/support_agent/spec.md` (the conversation); this spec says what the person sees and does, not how the operations work.

**What matters most** (the brief): a smooth flow that saves the enablement team time; visual polish matters less.

# Product spec

## Scope

Every screen of the app, for both users:
- **Enablement team:** the review queue, the change pages, the article library and article pages, the editor, the manual change form, the gaps list.
- **Support agent:** the ask screen (a conversation).
- **Learning (M-36 to M-44):** specified in `src/knowledge_brain/maintenance/learning/spec.md` (D-38); its screens are built in stage 7 (U-18).

## Requirements

### The app

- **U-1:** One app with a fixed top menu: Review queue, History, Library, New change, Gaps, Ask (History added 2026-12-08, U-22). The review queue is the home screen. There is no separate entry for support agents (D-32).
- **U-2:** A "your name" field at the top. Typed once and remembered by the browser, it is sent with every action and stored as who did it (accept, reject, edit, archive, Not relevant). It is not a login: anyone can type any name (D-32).
- **U-17:** A failed operation shows a clear, fixed message where it happened (e.g. "Accept failed. Retry."), with no internal details. The screen keeps working.

### The review queue (home)

- **U-3:** The home screen lists the changes that need attention, in this order:
  1. Blocked and failed changes (M-28), each saying what to do: what it waits for, or "failed, retry".
  2. Changes being processed ("processing…").
  3. Changes with pending proposals, each with its number of pending proposals.

  At the top, the total number of pending proposals. A change leaves the list once none of its proposals is pending, or when it is marked Not relevant.
- **U-4:** The home screen updates itself every few seconds, with no reload: a change from the feed appears by itself, and a "processing" row turns into "3 proposals waiting", "blocked" or "failed". No other screen updates itself, so nothing a person is typing is ever wiped (D-32).

### A change and its proposals

- **U-5:** Each change has its own page: the change itself (ID, source, date, type, plans affected, description, status), then all its proposals one below the other (M-11). Each proposal shows its kind (update, archive, new), the article with a link, the diff (U-6), its reason, and for a new article its open questions (M-27). A proposal already decided shows the outcome: accepted by whom and when, or rejected with the reason.
- **U-6:** The diff is shown line by line over the full article, like a diff on GitHub (D-32, changed 2026-12-08 at the user's request): unchanged lines plain, a removed line in red marked `-`, an added line in green marked `+`, and inside a changed line the words that changed are highlighted more strongly. Every line of the article is shown, not only the changed ones (the articles are short). A new article shows its full text. An archive proposal shows the full article with a notice: "This article will be hidden from answers."
- **U-7:** Actions on a pending proposal (M-12):
  - **Accept.**
  - **Edit and accept:** opens the editor (U-10) with the proposal's result filled in; the person's version is what goes live.
  - **Reject,** with an optional reason.

  An archive proposal has Accept and Reject only. An outdated proposal (M-14) says "The article changed after this proposal was drafted" and has Reject only.
- **U-8:** Blocking, in both directions (M-28):
  - A blocked change lists the proposals it waits for, with links.
  - A pending proposal that other changes wait for says so ("1 change waits for this proposal: CHG-003").
  - When nothing it waits for is still pending: "CHG-003 is no longer blocked", with Retry and Not relevant (optional reason, M-29).
  - A failed change has Retry and Not relevant.
  - After Retry, the change shows as processing on the home screen.
- **U-22:** The History screen lists every change that has left the review queue (U-3): processed with none of its proposals pending, or marked Not relevant. Newest first, by when it left the queue. Each row shows the change's ID and title, where it came from (feed or manual), when it finished, and its outcome in words:
  - "3 accepted (1 edited), 1 rejected" (with "1 outdated" when a proposal was outdated, M-14);
  - "no articles affected", when it made no proposals;
  - "not relevant", with who marked it and the reason (M-29).

  Each row opens the change's page (U-5), which already shows every proposal and its decision. Like every screen but the home screen, it doesn't update itself (U-4). (Was UL-9; approved by the user 2026-12-08.)
- **U-9:** Every link to a proposal (from the editor, a blocked change, an article page) opens its change page at that proposal.

### Articles

- **U-12:** The library lists every article with its title, category and tags. It can be filtered by category and searched either by words in the title and text, or by ID, whole or in part (e.g. `kb-024` or `024`); a choice next to the search box says which, words by default (D-32). Articles are listed by ID; archived ones come last, also by ID, labelled "archived" (by ID since 2026-12-08, at the user's request; it was by title).
- **U-13:** Each article has its own page: the live version, formatted, with its version number and when, by whom and how it last changed (initial load, accepted proposal, manual edit). Citations from the ask screen link here. An archived article's page still opens and says it is archived. The page has Edit and Archive; Archive asks to confirm first.
- **U-10:** One editor, used in two places (D-32):
  - **Manual edit** (Edit on an article page): filled in with the live version; Save creates a new live version (M-15).
  - **Edit and accept** (in the queue): filled in with the proposal's result; Accept accepts the proposal with the person's version.

  Fields: title, category (one of the five), tags, and the body as Markdown text. Title, category and body are required. Cancel leaves without changing anything.
- **U-11:** An article with a pending proposal can't be edited or archived (M-24). Its page says so and links to the proposal (U-9), instead of the Edit and Archive buttons.

### Versions

- **U-19:** An article page lists its versions, newest first: the number, when, by whom, and how it was made (initial load, accepted proposal with a link to its change, manual edit). The live one is marked.
- **U-20:** Opening a version shows its full content and a diff against the version before it, in the same before/after view as the review queue.

### New change

- **U-14:** The manual change form has the four fields of a feed change, all required (M-4). After sending, the person is back on the home screen, where the change is at the top as "processing". Processing starts right away, not at the feed's next check.

### Gaps

- **U-15:** The gaps list shows every question the agent declined, newest first: the question (in full, as the agent understood it, A-8), when it was asked, and why, in plain words ("not covered by the articles" or "couldn't be verified") (M-23). Read only (D-32).

### Ask (support agent)

- **U-16:** A conversation (src/knowledge_brain/support_agent/spec.md A-1, A-8). Questions and replies appear in order, like a chat. Each reply shows:
  - the full question the agent answered ("Answered: What is the monthly automation limit on the Pro plan?"), so the support agent sees it understood a follow-up;
  - an answer: the text with [1], [2] markers and its sources below (article ID, title, a link to the article page, U-13);
  - or a decline, or "Couldn't answer right now. Try again." (the fixed texts of the support agent spec).

  The conversation lives while the page is open; "New conversation" starts again (D-31).

### Room for learning (built in stage 7)

- **U-18:** Learning on the screens (stage 7, D-38): the reject box is unchanged and its reason is what a lesson is learned from; edit-and-accept has an optional lesson field; after a decision the card shows "Lesson N added" with Delete (M-42); a Lessons item in the menu lists the active lessons, each with Delete (M-43). The card does not show which lessons were used.

## The full loop, through the screens

The flow this stage must show (the "done when" of stage 6):
1. A change arrives from the feed and appears on the home screen as processing, then with its proposals waiting (U-3, U-4).
2. The reviewer opens it, reads each diff and reason, and accepts, edits and accepts, or rejects (U-5 to U-7).
3. On the ask screen, a question about that change is answered from the new version, with a link to the updated article (U-16, U-13).

## Out of scope

- **Logins and permissions** (the name in U-2 is not one).
- **Visual polish, mobile layouts.** Clean and readable is enough.
- **Learning** (stage 7).

## Later (beyond the MVP)

- **UL-1:** Push updates (the server tells the page when something changed) instead of the home screen asking every few seconds.
- **UL-2:** For long articles, show only the changed lines with a few lines of context around them, and a "show all" button.
- **UL-3:** After editing a proposal, show the diff again, so the reviewer sees what they changed.
- **UL-4:** On the ask screen, the exact quote and the article version under each source.
- **UL-5:** Saved conversations, with a list of past ones.
- **UL-6:** Handling a gap: answer it, so the answer becomes a change and a proposal goes through review; then mark the gap handled (with L-4).
- **UL-7:** Search the library by meaning, as the support agent does (useful at 1,000 articles).
- **UL-8:** Accept or reject several proposals at once, and skip to the next one (as in Intercom's suggestions).
- **UL-9:** Moved into scope as U-22 (2026-12-08). Still later: filtering the history by date or outcome.
- **UL-10:** Restore an earlier version: "Restore this version" on a version's page opens the editor filled with it, and Save makes a new live version marked as a restore (it was built as U-21 on 2026-12-08, then withdrawn by the user to keep the scope small; D-37).

## Changes this needs elsewhere

- **Edit and accept, and manual edit, take all four fields** (title, category, tags, body), not only the body: `maintenance/review.py`, D-26 and its tests.
- **A manual change is processed right after it is sent** (U-14), not at the listener's next check.
- **`docs/product-spec.md`:** a gap is "kept until someone handles it"; reword, since handling is in UL-6.
- **The endpoints** for every action above (D-26 left them to this stage).

# Technical spec

How U-1 to U-18 are built. Choices with options: D-33 (React, a thin front), D-34 (processing in the background). The rest below are conventions that follow from them; each can be questioned.

## UT-1: Stack and layout (D-33)

- **The front:** React with TypeScript, built by Vite, in a top-level folder `web/`. Libraries: `react`, `react-dom`, `react-router-dom` (one address per screen), `react-markdown` (article bodies). No state library, no component kit; plain CSS in one file.
- **A thin front.** The server returns data ready to show: the diff already split into lines and changed words, statuses, counts, and the fixed messages. React shows it and sends actions; it makes no business decision. Every rule stays in Python and is tested with pytest.
- **Python layout** (D-28 holds: `app/` is the only package that imports both sides):
  - `maintenance/screens.py`: everything the screens read, in one file (reads only, the user's choice on 2026-12-08: one place to point to): the queue and a change page, the article list with keyword search and an article page (archived articles included), and the diff by lines (UT-5). It reuses `blocked_changes`, `changes_waiting_for`, `list_gaps` and `keyword_search`. Not in `core/live_articles.py`: that is the support agent's contract and sees live articles only (M-21).
  - `app/api.py`: the `/api` routes (UT-3). Each route checks the input, calls one function of `maintenance/` or `support_agent/`, and turns its result into JSON (UT-4). No SQL in `app/`.
  - `app/web_app.py`: builds the app, includes the routes, serves the built front (UT-2).
- **Front layout:** `web/src/api.ts` (every call to the server and its types, in one place), `web/src/name.ts` (U-2), `web/src/pages/` (one file per screen), `web/src/components/` (shared pieces: proposal card, diff, editor form, menu).

## UT-2: Addresses, serving and one command

- **Screens (browser addresses):** `/` (queue), `/changes/:id` (a change; `#proposal-12` scrolls to a proposal, U-9), `/library`, `/articles/:id`, `/articles/:id/edit`, `/new-change`, `/gaps`, `/ask`.
- **JSON under `/api`.** `/release-notes` (the mock channel) and `/health` stay where they are. The manual form moves from `POST /changes` to `POST /api/changes`; its tests follow.
- **Serving:** FastAPI serves the built front (`web/dist`) from the same address and port. Any `GET` that is not `/api/...`, `/release-notes`, `/health` or a file returns `index.html`, so a reload on `/articles/kb-024` works (the browser router then shows the page). Same origin, so no CORS.
- **Caching (added 2026-12-08, after the demo showed an old screen after a rebuild):** `index.html` is sent with `Cache-Control: no-cache`, so the browser asks every time whether it changed (a small "not modified" answer when it didn't) and always learns the newest file names. Files under `assets/` are sent with `Cache-Control: public, max-age=31536000, immutable`: Vite puts a fingerprint of the content in their names, so a new build has new names and an old copy is never used by mistake. The standard policy for a built single-page app. API answers carry no caching, so data is always read fresh from the database.
- **One command still works:** the Dockerfile gets a first stage on `node:22-slim` that runs `npm ci` and `npm run build` in `web/`; the Python stage copies `web/dist` in. Still two services (`db`, `app`); `docker compose up` builds everything.
- **Development:** `uv run python -m knowledge_brain.app.main` as today, plus `npm run dev` in `web/`; Vite forwards `/api` to port 8000.

## UT-3: The endpoints

Every action takes `who` (the name, U-2). Every body is a Pydantic model with length limits (UT-9).

Queue and changes:
- `GET /api/queue`: `{pending_total, changes: [...]}`. Each change: `id`, `title`, `source`, `status`, `group` (`attention`: blocked or failed; `processing`: received or processing; `review`: has pending proposals), `pending_count`, and for a blocked change `waits_for` (`[{proposal_id, change_id, article_id}]`) and `ready` (M-28). Ordered by group as in U-3, then by `published_at`. Processed changes with no pending proposal, and `not_relevant` ones, are left out.
- `GET /api/changes/{id}`: the change (all its fields, `status`, `error_summary`, `waits_for`, `ready`) and its proposals in ID order. Each proposal: `id`, `kind`, `status`, `article_id`, `article_title`, `reason`, `open_questions`, `outdated` (pending, and the article's live version is no longer `base_version` or it is archived: shown as outdated before anyone clicks, M-14), `waiting_changes` (`changes_waiting_for`, M-28), `diff` (UT-5, updates only), `result` (`{title, category, tags, body}`: the article as it would go live; fills the editor for edit-and-accept), and when decided: `decided_by`, `decided_at`, `decision_reason`.
- `POST /api/changes`: the manual form (M-4). Saves, answers 201 with the change, then processes in the background (D-34).
- `POST /api/changes/{id}/retry`: claims the change at once. Claimed: 202, then processed in the background. Not claimable (a blocker still pending, or wrong status): 409 with the message and what it waits for.
- `POST /api/changes/{id}/not-relevant`: `{who, reason?}` (M-29).

Proposals:
- `POST /api/proposals/{id}/accept`: `{who, edited?}`, where `edited` is `{title, category, tags, body}` for edit-and-accept (U-10).
- `POST /api/proposals/{id}/reject`: `{who, reason?}`.

Articles:
- `GET /api/categories`: the five categories (from the one `Category` type in `maintenance/draft.py`).
- `GET /api/articles?q=&by=&category=`: `[{id, title, category, tags, archived}]`; live ones by ID, then archived ones by ID (U-12). `by` is `text` (the default) or `id`. With `text`, `q` uses the Postgres full-text index of the live version, as `keyword_search` does, over archived articles too; with `id`, `q` matches any part of the ID, case ignored.
- `GET /api/articles/{id}`: the live version (`title`, `category`, `tags`, `body`, `version`), `archived`, `last_change` (`{at, by, source, proposal_id, change_id}`), `pending_proposal` (`{id, change_id}` or null, U-11). Archived articles too (U-13).
- `PUT /api/articles/{id}`: `{who, title, category, tags, body}`, the manual edit (M-15).
- `POST /api/articles/{id}/archive`: `{who}` (M-16).

Gaps and ask:
- `GET /api/gaps`: `[{question, reason, asked_at}]`, newest first.
- `POST /api/ask`: `{question, history: [{question, reply_text}]}` → `{kind, question, text, sources: [{number, article_id, title, link}]}`. Quotes are not sent (U-16, UL-4). The server keeps nothing (D-31).

## UT-4: Results, status codes, messages

- **Every action answers `{outcome, message, ...}`** from the `Result` of `maintenance/review.py` (or its equivalent), with an HTTP status by outcome: 200 done (`accepted`, `rejected`, `saved`, `archived`), 409 a state conflict (`outdated`, `refused`: locked, already decided, still blocked), 503 a failed call to retry (`failed`), 404 not found, 422 bad input (FastAPI's own check).
- **The front shows `message` as it is.** It writes only one text of its own: "Couldn't reach the server. Retry." when there is no answer at all (U-17).
- After any action the page fetches its data again, so it always shows what the database holds.

## UT-5: The diff (U-6)

- Computed when a change page is read, for pending update proposals: the base version's body before, the body with the edits applied after (the diff is not stored, product-spec decision).
- Two levels, as on GitHub. First lines: `difflib.SequenceMatcher` on the lines of both bodies gives each line a kind, `same`, `removed` or `added`. Then words, inside each block of lines that was replaced: the removed lines and the added lines are compared word by word (words, punctuation marks and spaces as separate tokens, so "time" → "time." marks only the "."), and the tokens that changed are flagged.
- Shape: a list of lines `{kind: same | removed | added, segments: [{text, changed}]}`. A `same` line has one segment with `changed` false. A line wholly removed or added has its text as one segment with `changed` false (the line's colour already says it).
- Shown on the Markdown text as it is (the `**` marks show), one row per line. Rendering the Markdown inside the diff is left out; the articles are short and plain.

## UT-6: Processing in the background (D-34)

- **Manual form:** after saving, the route adds `process_received_changes` to FastAPI's `BackgroundTasks`; it runs right after the answer is sent. It processes every `received` change, oldest first; the claim (M-3) stops a change from being processed twice by it and the listener.
- **Retry:** `retry_change` is split in two: `claim_for_retry(conn, change_id) -> bool` (the existing single UPDATE) runs inside the request, so the answer says at once whether it was claimed; `process_change` runs in the background.
- **Nothing is lost on failure:** `process_change` already marks the change failed on any error (M-5); a background task that raises is logged by type only.
- **Two changes on one article at once:** caught by the existing check under lock at save time (T-3 step 7): the second is blocked.
- At scale: a real job queue with separate workers (logged in areas to improve).

## UT-7: The screens' own behaviour

- **The name (U-2):** kept in the browser's `localStorage` under `kb.name`. Action buttons are disabled until a name is set. Sent as `who`.
- **Polling (U-4):** only the queue screen asks `/api/queue` every 3 seconds (a timer started when the screen opens, stopped when it closes).
- **The conversation (U-16):** kept in the ask screen's state as a list of turns; each question sends the whole list (the agent uses its last 6, `MAX_HISTORY_TURNS`). "New conversation" empties it. `reply_text` is the reply's `text`.
- **Archive by hand** asks the browser's confirm dialog first (U-13).
- **Markdown** is shown with `react-markdown`, which does not render raw HTML, so text written by the model or a person can't inject a script.

## UT-8: Changes to the maintenance code

- `accept_proposal(..., edited: Content | None)` and `edit_article(..., content: Content)` take all four fields (U-10). The category must be one of the five; the title and body must not be empty. `final_article` stores all four. Updates D-26 ("edit-then-accept takes the whole edited body").
- `retry_change` split as in UT-6.
- New read functions in `maintenance/screens.py` (UT-1).

## UT-9: Security

- Input checked by Pydantic, with limits: name 1–80 characters, question 1–1,000, reason up to 1,000, title up to 200, body up to 20,000, tags up to 10 of up to 40 characters, history up to 20 turns.
- Error messages are fixed texts; no exception text, SQL or key reaches the front (core rule).
- React escapes text by default; `react-markdown` renders no raw HTML.
- No secrets in the front: it only calls `/api` on its own origin.

## UT-10: Room for learning (U-18)

- Built in stage 7 as `learning/spec.md` LT-4 and LT-7 say: `lesson` on the accept and reject answers, `GET /api/lessons`, `POST /api/lessons/{id}/delete`, the notice on the card and `LessonsPage.tsx`.

## UT-11: Version history (U-19, U-20, M-18, D-37)

- **Endpoints:**
  - `GET /api/articles/{id}/versions`: every version, newest first: `{version, created_at, created_by, source, proposal_id, change_id, live}`. An unknown article: 404.
  - `GET /api/articles/{id}/versions/{n}`: the version's content `{title, category, tags, body}` and the same details, with `diff` against version n−1 (`diff_lines`, UT-5; empty for version 1) and `changed_fields`: which of title, category and tags differ from version n−1 (the diff shows the body only, and a manual edit can change the other fields). An unknown article or version: 404.
- **Where the code goes:** the two reads in `maintenance/screens.py`, next to `article_page`. Nothing is written: versions were already kept (M-17).
- **Screens:**
  - The article page gets a Versions section: one row per version (number, when, who, how: initial load, accepted proposal with a link to its change, or manual edit), the live one marked; each row links to the version's page.
  - A new page `/articles/:id/versions/:n`: the content, the changed fields and the diff.

## UT-12: The History screen (U-22)

- **Endpoint:** `GET /api/history`: newest first, by `finished_at` then ID. Each row: `{id, title, source, status, finished_at, accepted, edited, rejected, outdated, closed_by, closed_reason}`. `status` is `processed` or `not_relevant`; `edited` counts the accepted proposals the reviewer edited first. The front turns the counts into words ("3 accepted (1 edited), 1 rejected"); which changes are listed is decided in Python.
- **One rule for "left the queue":** `history(conn)` in `maintenance/screens.py` uses the queue's own `_group`: a change is in the history exactly when `_group` returns `None`. One definition, so a change is never in both screens or in neither.
- **When it finished:** `closed_at` for a Not relevant change; otherwise the later of `processed_at` and its proposals' last `decided_at` (an outdated proposal has no `decided_at`, and a change with no proposals has only `processed_at`).
- **Edited:** an accepted proposal with `final_article` set, which is stored only when the reviewer edited before accepting.
- **Screen:** `web/src/pages/HistoryPage.tsx` at `/history`, and History in the menu after Review queue. Each row links to `/changes/:id`.

# Tests

Written before the code. Each test names the requirement it proves. Two kinds:
- **Endpoint tests** (pytest, FastAPI's TestClient): a fake model and a fake embedder, the real Postgres test database. Free and fast. Because the front is thin (D-33), almost every behaviour of the screens is proved here. FastAPI's TestClient runs background tasks before it returns, so processing in the background (D-34) is checked in the same test.
- **One loop test** (pytest with Playwright, a real browser, marked `e2e` so it can be run on its own): proves the screens and the server work together, the "done when" of stage 6.

No unit tests for the TypeScript: the front holds no rules of its own.

## Endpoint tests

### The queue

- **UI-1 (U-3):** with one blocked, one failed, one processing, one with 2 pending proposals, one processed with none pending, and one Not relevant: `/api/queue` lists blocked and failed first, then processing, then the one with `pending_count` 2; `pending_total` is 2; the last two are not listed.
- **UI-2 (U-3, U-8, M-28):** a blocked change lists what it waits for (proposal, change, article) with `ready` false; after that proposal is rejected, `ready` is true.

### A change page

- **UI-3 (U-6, UT-5):** an update that replaces "250" with "1,000" in one line: the diff has that line once as `removed`, with "250" the only changed segment, and once as `added`, with "1,000" the only changed segment; every other line is `same`. The `same` and `removed` lines joined give the base body exactly, and `same` and `added` give the new body. A second case adds a sentence after "time" in a line: only the added tokens are changed, not "time".
- **UI-4 (U-5):** a new-article proposal has its `result` (title, category, tags, body) and its open questions, and no diff; an archive proposal has no diff and its reason.
- **UI-5 (U-7, M-14):** after the article gets a new version by another route, the proposal shows `outdated` true; accepting it answers 409 with the outdated message, and nothing is written.
- **UI-6 (U-8, M-28):** a pending proposal that a blocked change waits for lists that change in `waiting_changes`.
- **UI-7 (U-5):** a rejected proposal shows who rejected it, when, and the reason.

### Accept and reject

- **UI-8 (U-7, M-13):** accept: 200; the article's live version goes up by one, and `/api/articles/{id}` shows the new text.
- **UI-9 (U-10, UT-8):** edit-and-accept with a new title, category, tags and body: the new live version has all four; `final_article` holds all four; the proposal's own `edits` or `new_article` is unchanged.
- **UI-10 (U-10, UT-9):** edit-and-accept with a category outside the five, or an empty title or body: 422, and nothing is written.
- **UI-11 (U-7):** reject with a reason: 200; the reason is stored; the article is unchanged.
- **UI-12 (U-17, UT-4):** the fake embedder fails on accept: 503 with "Accept failed. Retry.", no exception text in the body, and the proposal is still pending.
- **UI-13 (UT-4):** accepting an already decided proposal: 409.

### Changes

- **UI-14 (U-14, D-34):** `POST /api/changes`: 201 with `MAN-001`; when the call returns, the change is processed and its proposals exist (the background task ran). The existing manual-form tests (Recv-4, Recv-5) move to `/api/changes`.
- **UI-15 (U-8, D-34):** retry on a failed change: 202, then processed. Retry on a blocked change whose blocker is still pending: 409 naming it, and no model call.
- **UI-16 (U-8, M-29):** Not relevant on a blocked change: 200, it leaves the queue, `closed_by` and the reason are stored. On a processed change: 409.

### Articles

- **UI-17 (U-12):** the list has every article by ID, archived ones last and flagged; `category=Views` returns only Views; `q=Gantt` returns exactly the articles whose live text contains it, an archived one included. With `by=id`, `q=kb-002`, `q=002` and `q=KB-002` each return only kb-002; with `by=text` (the default), `q=kb-002` finds nothing, since an ID is not a word in the text; any other `by` is a 422.
- **UI-18 (U-13):** an article page has its live version number and `last_change` (when, by whom, how; for an accepted proposal, its proposal and change); `pending_proposal` while one is pending; an archived article is still returned, with `archived` true.
- **UI-19 (U-10, M-15):** a manual edit of all four fields: 200, a new live version with `source` manual and the four new values.
- **UI-20 (U-11, M-24):** a manual edit or archive of an article with a pending proposal: 409 with the proposal's ID, and nothing is written.
- **UI-21 (U-13, M-16):** a manual archive: 200; the article is flagged archived, and the support agent's search no longer finds it.

### Gaps and ask

- **UI-22 (U-15):** gaps come newest first, each with its question, time and reason.
- **UI-23 (U-16, D-31):** ask with a history of one turn: the fake model's rewrite call gets that turn; the reply has `kind`, the full `question`, `text`, and sources with `link` `/articles/{id}`; no quote is sent.
- **UI-24 (U-16, A-6):** the fake model fails: 200 with `kind` failed and the fixed text, and no gap.

### The app

- **UI-25 (U-2, UT-9):** an action with no `who`, a `who` over 80 characters, or a body over the limits: 422.
- **UI-26 (UT-2):** with a built front present, `GET /articles/kb-024` returns `index.html`; `GET /api/nothing` is a 404 in JSON; `/health` and `/release-notes` still answer as before. `index.html` (also when served for a screen address) has `Cache-Control: no-cache`; a file under `assets/` has `immutable`.
- **UI-27 (UT-1):** `src/knowledge_brain/app/` holds no SQL (added to `tests/test_boundaries.py`).

### Versions

- **UI-28 (U-19, M-18):** after an accepted proposal and a manual edit of kb-001, its versions come 3, 2, 1, with 3 live; 3 is `manual` by its editor; 2 is `proposal` with its proposal and change; 1 is `seed`. An unknown article: 404.
- **UI-29 (U-20):** version 2 has its content, the body diff against version 1 and no changed fields; version 3 (a title edit) has `changed_fields` `["title"]`; version 1 has an empty diff; an unknown version or article: 404.

### History

- **UI-33 (U-22):** with a processed change with two accepted proposals (one edited) and one rejected, a processed change with no proposals, a Not relevant change with a reason, a processed change with a pending proposal, a blocked one and a failed one: the history lists only the first three, newest first by when they finished, with their counts, and the Not relevant one with who and why.
- **UI-34 (U-22, U-3):** a change whose last pending proposal is rejected leaves the queue and appears in the history with one rejected.

## The loop test (Playwright, fake model, `e2e`)

- **Loop-1 (stage 6 "done when"; U-3, U-4, U-5, U-7, U-14, U-16, U-13):** with the app running on the test database and a fake model that answers for one change:
  1. Set the name; send a change through the New change screen.
  2. The queue shows it as processing, then with its proposals, with no reload.
  3. Open it; the proposal shows its diff; click Accept.
  4. On the ask screen, ask about the change; the reply cites the article.
  5. Follow the citation; the article page shows the new text and version 2.
