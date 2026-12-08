# Knowledge Brain

TaskFlow's support team asks questions and gets answers from the help-center articles, each fact backed by a quote. When the product changes, the system suggests edits to the articles it affects. A person approves each edit before answers use it.

## Install

You need Docker Desktop, an Anthropic API key and a Voyage AI API key (used for search).

Windows:

```powershell
winget install -e --id Docker.DockerDesktop; winget install -e --id Git.Git; winget install -e --id astral-sh.uv
```

macOS:

```bash
brew install --cask docker && brew install git uv
```

Open Docker Desktop once after installing. (`uv` is only needed to run the evaluation.)

## Run

```bash
cp .env.example .env     # then add your two API keys to .env
docker compose up --build
```

Open http://localhost:8000 and type your name at the top. Every review is saved under that name.

## What happens after it starts

1. The 30 articles are loaded into the database (first run only, under a minute).
2. A simulated release-notes feed posts one of the 4 product changes every minute.
3. The app picks up each new change once, and works on one change at a time: it finds the articles the change affects and writes suggested edits.
4. The change appears in the **Review queue**, usually within a minute of being posted.

One rule to know: if a change needs an article that is already waiting for your review, it waits (shown as *blocked*) until you decide on that article. So CHG-004, which corrects CHG-001, waits until you review CHG-001.

## The screens

- **Review queue:** changes waiting for you. Each suggested edit shows the article before and after, and why it was suggested. Accept, edit then accept, or reject.
- **History:** changes you finished, and what you decided on each edit.
- **Lessons:** what the system learned from your reject reasons and edit notes. It uses every lesson the next time it suggests edits. Delete any lesson that is wrong.
- **Library:** all articles. Search by text or ID, open an article to see its past versions, or edit it by hand.
- **New change:** report a change yourself, e.g. "Guests can now comment on boards on the Pro plan."
- **Gaps:** questions the system couldn't answer and you chose to add, i.e. what the articles are missing.
- **Ask:** chat with the support agent. Try "What is the Standard plan's monthly automation limit?" before and after accepting CHG-001 and CHG-004 (250, then 1,500). When it can't answer, it asks whether to add the question to Gaps (Yes / No).

## Architecture

```
  release notes ─┐
                 ├→ find affected articles → decide → draft edits → Review queue → you approve
  New change ────┘        (search)          (model)    (model)                        │
                                                                                      ▼
          Ask → search → answer (model) → check every quote ←──────────── live articles
                                                                     (Postgres + pgvector)
```

One Python app (FastAPI) with two parts that share only the **live articles**, the approved version of each article:

- **Maintenance** (`src/knowledge_brain/maintenance/`) turns product changes into suggested edits and saves your reviews.
- **Support agent** (`src/knowledge_brain/support_agent/`) answers questions. It never sees an edit that wasn't approved.

In both parts, code runs a fixed list of steps and the model makes one narrow decision per step. Code checks every model answer before using it. All model steps use Claude Haiku; Voyage turns text into vectors for search. The screens are React (`web/`).

**When a product change arrives:**

1. Search finds the 10 articles most related to the change.
2. The model decides, for each one: update it, archive it, or leave it. For each update it quotes the sentence that is now wrong. Code checks the quote really is in the article.
3. The model writes the edits for each article to update, as exact find-and-replace pairs, or writes a new article if nothing covers the change. Code checks every edit fits the current text.
4. The edits are saved together. If any step fails, the change is marked *failed* and the screen offers a retry.

**When you accept an edit:** code first checks nobody changed the article since the edit was written. If someone did, the edit is marked *outdated* instead of overwriting their work. Otherwise the article gets a new version, and answers use it immediately. If you reject an edit with a reason, or add a note while editing, the model turns it into a lesson.

**When someone asks a question:**

1. A follow-up such as "and on Pro?" is first rewritten into a full question.
2. Search finds the 5 most related live articles.
3. The model answers, quoting the article for every fact, or says the articles don't cover it. A message that isn't a product question ("hi", "thanks") gets a short reply with no product facts.
4. Code checks every quote is really in the article. If one isn't, the model gets one more try; then the system declines.
5. A decline asks whether to add the question to **Gaps**; Yes saves it.

## Key decisions and trade-offs

- **One database (Postgres with pgvector)** for articles, versions, vectors, changes and reviews. Approving an edit is a single transaction, and search combines meaning and keywords in one query. *Trade-off:* a dedicated vector database is faster at millions of documents; at this size it only adds a second store to keep in sync.
- **Search first, then the model.** The model only looks at the 10 articles search returns. I measured search alone first: those 10 included every affected article. *Trade-off:* an article search misses is never considered, so the 10 is a setting to re-measure as the library grows.
- **Decide and draft are separate model calls.** *Trade-off:* more calls and more time, but each answer is small enough for code to check.
- **Edits are find-and-replace pairs, not a rewritten article.** You see exactly what changes. *Trade-off:* reorganizing a whole article this way is awkward; you do that in the editor.
- **Answering is a fixed sequence, not an agent that searches as often as it likes.** *Trade-off:* a question that needs two searches gets a decline. Here a wrong answer is worse than no answer.
- **Claude Haiku for every step:** the cheapest model, and it passed every test. A step moves to a stronger model only after a measured failure. *Trade-off:* the decide step takes about 10 seconds.
- **Lessons are short written rules,** all sent with every request for edits, and visible to you. *Trade-off:* the prompt grows with each lesson; fine for tens, not hundreds.
- **A change that needs an article already under review waits.** Two suggested edits never compete for one article. *Trade-off:* you review in order, and you retry the waiting change by hand.

## Left out, and what I'd do next

The brief allows 4 to 8 hours, so I built the full loop first and left out what it doesn't need:

- **Login.** You type a name. A real deployment needs accounts and roles.
- **Restoring an older version of an article.** Every version is kept and you can view it, but there is no restore button. A safe restore needs its own review step.
- **Warning during review.** Until you approve an edit, answers still use the old article text. Next: warn when an answer uses an article that has an edit waiting.
- **Gaps for half-answered questions.** If the articles answer only part of a question, the missing part isn't saved under Gaps.
- **Speed.** Changes are processed one at a time, and edits within a change one after another. Fine for 4 changes; see Scale.
- **Visual design.** I spent the time on a smooth review flow rather than on looks. Next: a design pass with side-by-side comparisons and keyboard shortcuts for accept and reject.
- **Database migrations.** The schema file runs on every start, which works until there is real data to keep.

## Scale: 1,000 articles, 50 changes a week

What stays the same: search before the model, and a person approves every edit. What changes:

- **Search:** split long articles into sections for search (answers still cite the whole article), and add a vector index once search slows down.
- **Finding affected articles:** narrow by category and plan first, then search inside that group. The model's work per change stays the same however many articles there are.
- **Speed:** a job queue with separate workers, edits written in parallel, and a time limit on every outside call. A change is ready in under a minute, and a restart never loses work.
- **Cost:** about one cent per change today, so 50 a week cost under a dollar. Next: cache the parts of each prompt that never change, use the half-price Batch API for changes that aren't urgent, and send only the lessons relevant to a change.
- **Reviewer workload, the real limit:** 50 changes means a few hundred suggested edits a week. Route each one to the owner of its category, show the risky ones first (archives and contradictions before a changed number), and merge two changes to the same article into one edit instead of making one wait.

## Evaluation

```bash
uv run python evals/answer_check.py
```

Asks the support agent 15 hand-written questions and prints PASS or FAIL for each, with the answer and its quotes. Run it while `docker compose up` is running. It costs under one cent.

The questions cover facts that never change, facts a product change updates, two articles that disagree, and topics the articles don't cover. A question about a product change has two right answers: one before you approve its edits (the old fact, or a decline) and one after. The script checks the live articles and picks the right one, so it passes both on a fresh install and after every change is approved.

Last run, on a fresh install: 15/15.
