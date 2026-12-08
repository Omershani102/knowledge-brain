# Knowledge Brain: the main spec

What the system does and why, shared by every part. Each part has its own spec next to its code, with its requirements, technical design and tests:
- **Maintenance** (changes, proposals, review, versions): `src/knowledge_brain/maintenance/spec.md`.
- **Learning** (lessons from the reviewer's feedback): `src/knowledge_brain/maintenance/learning/spec.md`.
- **Support agent** (answering questions): `src/knowledge_brain/support_agent/spec.md`.
- **The screens** (review queue, library, editor, gaps, ask): `src/knowledge_brain/app/spec.md`.

## The brief, in short

TaskFlow is a fictional work-management product whose help-center articles go stale as the product changes. Knowledge Brain answers support questions from the articles, with citations, and keeps the articles up to date: a product change arrives → the system proposes edits → a person reviews → answers come from the latest approved version.

What the brief stresses beyond the feature list:
- **Wrong is worse than no answer.** When the articles don't cover a question, decline and flag the gap.
- **The whole loop first.** A simple version of the full flow beats a perfect version of one part.
- **A smooth flow for the enablement team** matters more than visual polish.
- **Every support question goes through the system,** so declines are a signal for the team.
- **The release-notes feed is simulated** as notes posted to a channel, picked up with no button click and never processed twice.
- **Areas to improve** show what we would do next; each spec keeps them in its "Later" list.

## 1. Users

**Support agent.** An internal user who handles customer questions. They ask the system and get one of two outcomes:
- An answer, with the articles it is based on cited.
- An honest "the knowledge base doesn't cover this", and the gap is flagged.

**Enablement team member.** Owns the correctness of the articles. They review proposals and accept, edit-and-accept, or reject each one. They also edit articles by hand and describe product changes in a form. Their goal: a correct knowledge base for less of their time.

**Automatic change feed.** Not a person, but an actor. It publishes product-change announcements, and the system reacts to them with no one clicking a button.

**Why the asker is a support agent and not the end customer:** an internal user can see full detail, such as which article each statement came from. And when the system flags a gap, there is someone who sees it and can act on it.

## 2. Overview

Two sides that meet in one place:
- **The write side (maintenance):** changes arrive (automatic feed or manual form) → the system drafts proposals → a person reviews → accepted proposals go live. Manual edits also go live directly.
- **The read side (support agent):** answers only from live articles, or declines.
- **The meeting point:** the live articles. The support agent never sees drafts or proposals.
- **The way back:** when the agent declines, the support agent can add the question to the gap list for the write side.

## 3. Entities

- **Article:** a help-center article with a stable ID (e.g. `kb-024`) and a page in our app that citations link to. It can be archived: hidden from answers, but kept, and its page says so.
- **Article version:** the article's content (title, category, tags, body) at one point in time. Every content change creates a new version; exactly one version is live.
- **Product change:** an announcement of a change, from the feed (`CHG-001`) or entered by hand (`MAN-001`). Remembered so it is never processed twice, and so proposals can point to their cause.
- **Proposal:** a suggested action on one article (new, update, archive) because of one change, with the reason and the version it was drafted against. The reviewer's decision is stored on the proposal.
- **Gap:** a question the knowledge base could not answer, listed for the enablement team.
- **Lesson:** one short instruction for future proposals ("When ..., do ..."), written by a model call from a reviewer's reject reason or edit lesson, and given to the model on every proposal while it is active.

### Decisions

- **One proposal per article, grouped under its change.** The reviewer decides on each one separately: the system can be right on some articles and wrong on others, and learning needs to know exactly which proposal was rejected.
- **Archiving is a field on the article, not a new version.** Archiving is a state of the article, not a change to its content. Its history is not lost: an archive from the system goes through an accepted proposal that records the change, the reason, the reviewer and the time.
- **Citations link to our own article page.** The source `url` in the data is fake and leads nowhere.
- **The diff is not stored.** It is computed from the base version and the proposal when shown.
- **No logins.** "Who" is a name typed in the app.
