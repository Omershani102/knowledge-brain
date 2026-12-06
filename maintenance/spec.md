# Maintenance spec: keeping the articles up to date

**Status:** product spec reviewed and approved with the user (2026-12-06). Product questions closed except two left open by the user (3 and 6, see the end); two questions move to the technical spec. Technical design and tests: not started.

The order for this part: product spec → technical spec → tests → code. Each step is approved by the user before the next one starts. The users, overview and entities are in `docs/product-spec.md`; read it first.

**MVP first.** The first build covers what the brief requires. Ideas beyond the brief are kept in the "Later" list at the end, which also feeds "areas to improve" in the README. Requirement IDs are stable: a requirement moved to Later keeps its ID and points to its Later entry.

## Scope

The write side of the system: everything that changes the articles.
- Loading the initial articles.
- Receiving product changes (automatic feed and manual entry).
- Finding the affected articles and drafting proposals.
- Reviewing proposals, and manual edits.
- Versions and conflicts.
- Learning from review feedback.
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
- **M-25:** Only articles that are not archived are considered. A change never proposes to restore an archived article (see L-6).
- **M-9:** Every proposal states why it was made and which change triggered it.
- **M-10:** Moved to Later (L-1).

### Review

- **M-11:** Pending proposals are grouped under the change that triggered them. Each one shows a before/after diff, its reason, and its change.
- **M-12:** For each proposal, the reviewer can accept, edit then accept, or reject, optionally with a reason.
- **M-13:** An accepted proposal goes live immediately: the next answer from the support agent uses it. The article's content and its search index are updated together, as one step, so the agent never finds the article by its old text or reads text its search doesn't know about. (This absorbs the former M-22.)
- **M-14:** If the article changed after the proposal was drafted, or was archived, the proposal is shown as outdated and cannot be accepted as is. Nothing is silently overwritten. On accept, the system checks that the article is still at the version the proposal was drafted on and still not archived.

### Manual edit

- **M-15:** An enablement team member can edit by hand any article that has no pending proposal. Saving creates a new version that is live immediately.
- **M-16:** An enablement team member can archive by hand any article that has no pending proposal.
- **M-24:** An article with a pending proposal is locked for manual edit and manual archive. The editor shows that a proposal is pending and links to it. To change the article, the reviewer first accepts, edits-and-accepts, or rejects the proposal.

### Versions

- **M-17:** Every content change creates a new version. Old versions are kept and never changed.
- **M-18:** Moved to Later (L-2). The brief marks it optional; M-17 keeps every version, so it can be added without changing the data.

### Learning from feedback

Built after the whole loop works (change → proposal → review → live → answer). Required by the brief, so not in Later.

- **M-19:** Past accepts, rejects (with their reasons) and edits are used to improve future proposals.
- **M-20:** The improvement can be shown: reject a kind of proposal, then a similar change produces a better proposal.

### The contract with the read side

- **M-21:** The support agent sees only the live version of articles that are not archived. Drafts and proposals are never visible to it.
- **M-22:** Merged into M-13.
- **M-23:** Questions the support agent could not answer (gaps) are listed for the enablement team, each with the question and when it was asked.

## Flows

**Initial load:** start → if the store is empty, load the 30 articles as version 1, live.

**Change from the feed:**
1. The scheduled job reads the feed.
2. Changes already received are skipped.
3. Each new change is recorded and processed: find affected articles → draft proposals → save the proposals and mark the change processed, together.
4. The proposals wait in the review queue.

**Manual change:** the team member fills in the change form → it is recorded as a change → same as steps 3 and 4 above.

**Review:**
1. The reviewer opens a change and sees its proposals.
2. For each proposal: accept, edit and accept, or reject with an optional reason.
3. On accept, the system checks that the article is still at the version the proposal was drafted on, and not archived.
   - **Still current:** a new version is created and goes live (content and search index together), and the proposal is marked accepted.
   - **Changed since:** the proposal is marked outdated and nothing is written.

**Manual edit:** if the article has a pending proposal, editing is blocked and the editor links to the proposal. Otherwise: the team member edits and saves → a new version goes live.

**Archive:** by an accepted proposal, or by hand when the article has no pending proposal → the article is hidden from the support agent.

## Rules

- **Only a human puts content live.** The model only proposes. Nothing goes live without an accept or a manual edit.
- **A change is processed once.**
- **A proposal is accepted only against the version it was drafted on.**
- **An article with a pending proposal is locked for manual edit and manual archive.**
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
- **L-2 (was M-18):** View an article's history and restore an earlier version (restoring creates a new version with the old content). Deferred: optional in the brief.
- **L-3:** Redraft an outdated proposal automatically after the article changes. Depends on open questions 3 and 6.
- **L-4:** A "write an article about this" button next to each gap, creating a new-article proposal through the manual-change flow. Deferred: not in the brief.
- **L-5:** Scan for already-outdated articles at load time (the brief says some may be). Deferred: the brief asks only to react to changes, and the feed's changes surface most of them.
- **L-6:** A change can propose to restore an archived article (e.g. a removed feature comes back), as a fourth proposal type. Deferred: not in the brief, and none of the 4 changes needs it.

## Open questions

The original questions keep their numbers so earlier notes still match.

### Closed (2026-12-06, recorded in `docs/design.md`)

- **2. Manual changes:** a form with the same fields as a feed change, all required; no model extraction (M-4, D-6).
- **5. Archived articles:** a change never proposes to restore one; deferred to L-6 (M-25, D-7).
- **7. The feed:** one change at a time, in `published_at` order, at a configurable interval (M-2, D-5).
- **9. New article alongside updates:** yes, using the brief's wording "the change isn't covered anywhere yet" (M-8, D-8).

### Moved to the technical spec

- **1. Finding affected articles:** semantic search, exact-term search (important for renames), metadata (plans, category, tags), then a model check per candidate. Which mix? To be measured, not assumed.
- **8. Storage:** where versions, proposals and changes live. Must support "all or nothing" for M-5 and M-13, and a uniqueness guarantee for M-3. Readability of the articles matters to the user.

### Open until learning is built

- **4. Learning approach:** a rules file written from rejections, past similar decisions given as examples, or both. Who approves a learned rule?

### Left open by the user (must be closed before code)

These are not hypothetical: CHG-004 corrects CHG-001's Standard-plan limit, so two changes hit the same automation-limit articles in the demo.
- **3. Outdated proposals:** reject only, or also "redraft against the current version"? Closely tied to question 6.
- **6. One article, two changes:** a new change hits an article that already has a pending proposal from an earlier change. Options discussed so far:
  - **Two separate proposals, each drafted on the live version.** When one is accepted, the other becomes outdated (M-14). Simple, but the second change is lost unless it can be redrafted.
  - **Plus redraft:** the outdated proposal is redrafted on the new version, either automatically or by a "redraft" button. Reuses the drafting step; the button version has no background work.
  - **Queue:** don't draft the second proposal until the first is resolved. Nothing lost, but the change is only partly processed (conflicts with M-5) and the reviewer can't see the overlap.
  - **Merge** both changes into one proposal. Rejected direction: one proposal would point to two changes, so the reviewer can't accept one and reject the other, and learning can't tell which was rejected.
  The user wants nothing lost and nothing merged, and the system kept simple.
