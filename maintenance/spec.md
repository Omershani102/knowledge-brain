# Maintenance spec: keeping the articles up to date

**Status:** product spec drafted, not yet reviewed line by line. Technical design and tests: not started.

The order for this part: product spec → technical spec → tests → code. Each step is approved by the user before the next one starts. The users, overview and entities are in `docs/product-spec.md`; read it first.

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

- **M-1:** On first start, the 30 articles from `data/taskflow-kb-articles.json` are loaded as version 1 and are live, with no manual step. Starting again does not duplicate them.

### Receive changes

- **M-2:** A scheduled job reads a mock release-notes feed built from `data/taskflow-product-changes.csv`, as if release notes were being posted to a channel. New changes are picked up with no button click.
- **M-3:** No change is processed twice: not if the feed returns it again, not after a restart, not if two runs overlap.
- **M-4:** An enablement team member can describe a change in free text (e.g. "Guests can now comment on boards on the Pro plan"). It then goes through the same flow as a feed change.
- **M-5:** A change is either fully processed (all its proposals exist) or not at all. If processing fails, the change is marked failed, the reviewer sees that, and it can be retried.

### Find articles and propose

- **M-6:** For each change, the system finds the affected articles. The release notes don't name them.
- **M-7:** For each affected article, the system proposes one of:
  - **Update:** the article is now partly wrong. The proposal shows exactly what changes.
  - **Archive:** the article is no longer true.
- **M-8:** If the change isn't covered by any article, the system proposes a new article, fully written.
- **M-9:** Every proposal states why it was made and which change triggered it.
- **M-10:** A change that affects no article is still marked processed, with the reason, so the reviewer can see it was handled and not lost.

### Review

- **M-11:** Pending proposals are grouped under the change that triggered them. Each one shows a before/after diff, its reason, and its change.
- **M-12:** For each proposal, the reviewer can accept, edit then accept, or reject, optionally with a reason.
- **M-13:** An accepted proposal goes live immediately: the next answer from the support agent uses it.
- **M-14:** If the article changed after the proposal was drafted, or was archived, the proposal is shown as outdated and cannot be accepted as is. Nothing is silently overwritten.

### Manual edit

- **M-15:** An enablement team member can edit any article by hand. Saving creates a new version that is live immediately.
- **M-16:** An enablement team member can archive an article by hand.

### Versions

- **M-17:** Every content change creates a new version. Old versions are kept and never changed.
- **M-18 (optional):** The history of an article can be viewed, and any earlier version can be restored. Restoring creates a new version with the old content.

### Learning from feedback

- **M-19:** Past accepts, rejects (with their reasons) and edits are used to improve future proposals.
- **M-20:** The improvement can be shown: reject a kind of proposal, then a similar change produces a better proposal.

### The contract with the read side

- **M-21:** The support agent sees only the live version of articles that are not archived. Drafts and proposals are never visible to it.
- **M-22:** Going live is one step. There is never a moment when the support agent sees half an update, for example new text with an old search index.
- **M-23:** Gaps reported by the support agent are visible to the enablement team.

## Flows

**Initial load:** start → if the store is empty, load the 30 articles as version 1, live.

**Change from the feed:**
1. The scheduled job reads the feed.
2. Changes already received are skipped.
3. Each new change is recorded and processed: find affected articles → draft proposals → save the proposals and mark the change processed, together.
4. The proposals wait in the review queue.

**Manual change:** the team member writes free text → it is recorded as a change → same as steps 3 and 4 above.

**Review:**
1. The reviewer opens a change and sees its proposals.
2. For each proposal: accept, edit and accept, or reject with an optional reason.
3. On accept, the system checks that the article is still at the version the proposal was drafted on.
   - **Still current:** a new version is created and goes live, and the proposal is marked accepted.
   - **Changed since:** the proposal is marked outdated and nothing is written.

**Manual edit:** the team member edits and saves → a new version goes live → pending proposals on that article become outdated.

**Archive:** by an accepted proposal or by hand → the article is hidden from the support agent → pending proposals on it become outdated.

## Rules

- **Only a human puts content live.** The model only proposes. Nothing goes live without an accept or a manual edit.
- **A change is processed once.**
- **A proposal is accepted only against the version it was drafted on.**
- **Versions are never changed or deleted.**
- **Every proposal points to a change and has a reason.**
- **A failed model call is a state, not a crash.** The change or proposal shows "failed, retry", with no internal details.

## Out of scope

- **Logins and permissions:** "who" is a name typed in or a fixed user.
- **Several reviewers working on the same proposal at the same time.**
- **A real Slack or channel integration:** the feed is a mock.
- **Hard delete of articles:** archive only.
- **Notifications** to reviewers.

## Open questions

Close these with the user one at a time, before or during the technical design.
1. **Finding affected articles:** semantic search, exact-term search (important for renames), metadata (plans, category, tags), then a model check per candidate. Which mix? To be measured, not assumed.
2. **Manual changes:** does the system extract a title, type and plans from the free text, or keep only the text?
3. **Outdated proposals:** reject only, or also "redraft against the current version"?
4. **Learning approach:** a rules file written from rejections, past similar decisions given as examples, or both. Who approves a learned rule?
5. **Archived articles:** can a change propose to restore one, for example when a feature comes back?
6. **One article, two changes:** what happens when a new change hits an article that already has a pending proposal from an earlier change?
7. **The feed:** does the mock release all 4 changes at once, or one at a time by `published_at`? One at a time makes the demo clearer.
8. **Storage (technical):** where versions, proposals and changes live. Must support "all or nothing" for M-5 and M-22, and a uniqueness guarantee for M-3. Readability of the articles matters to the user.
