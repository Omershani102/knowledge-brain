# Learning spec: improving proposals from the reviewer's feedback

**Status:** 2026-12-08. Product spec: approved by the user, 2026-12-08 (question 4 of the maintenance spec, D-30). Technical spec, tests and code: not started.

The order for this part: product spec → technical spec → tests → code, each approved before the next. The users, overview and entities are in `docs/product-spec.md`; read it first. Learning serves the write side: it changes how proposals are drafted, so read `src/knowledge_brain/maintenance/spec.md` (Find articles and propose, Review) too. Requirement IDs keep the `M-` prefix they were given in the maintenance spec, so earlier notes still match.

# Product spec

## Scope

How past accepts, rejects and edits improve future proposals (part D of the brief):
- Learning a rule from a reviewer's decision.
- Keeping rules free of duplicates and contradictions.
- Picking the rules relevant to a change, and giving them to the model.
- Showing the reviewer what was learned and where it was applied.

The screens (the notice, the rules on a proposal, the rules list) are specified in the reviewer-UI spec; this spec defines their behaviour.

## Requirements

- **M-19:** Past accepts, rejects (with their reasons) and edits are used to improve future proposals.
- **M-20:** The improvement can be shown: reject a kind of proposal, then a similar change produces a better proposal.

How (D-30): the system learns short rules from the reviewer's decisions, and gives the relevant ones to the model when it drafts the next proposals.
- **M-30:** After a reject with a reason, or an edit before accepting, the model may write a rule: a short, general instruction for future proposals (e.g. "When a plan limit rises, update the number; don't propose archiving"). A one-off reason ("already fixed by hand", a typo) yields no rule.
- **M-31:** A learned rule is saved and active at once, with no approval step. The reviewer is told right away what was learned ("Rule added: ...", "Rule replaced: ..."), and can edit or delete it from that notice. This is allowed because a rule shapes only proposals, which a human still reviews: no rule can put content live.
- **M-32:** A new rule never silently duplicates or contradicts an active one. When a rule is written, the similar active rules are considered with it, and the outcome is one of: add a new rule, replace an existing one, or nothing (already known). The notice says which.
- **M-33:** Only the rules relevant to the change at hand are given to the model, never all of them, so the instructions stay short as rules grow. A rule is relevant by its kind (the type of change, the kind of proposal, and whether it is about deciding or about writing) and by how similar the change it was learned from is to the current one.
- **M-34:** Every proposal shows the rules that were applied to it. Each can be edited or deleted from there, so a rule that spoils proposals is found where its damage shows.
- **M-35:** All rules are listed in one place, where they can be edited or deleted.

## Flow

1. The reviewer rejects a proposal with a reason, or edits it and accepts.
2. The model gets the proposal, the reviewer's decision, and the similar active rules. It answers: no rule, add a rule, replace a rule, or nothing new.
3. The rule is saved and active at once, and the reviewer sees a notice with Edit and Delete.
4. On the next change, the relevant rules are picked and given to the model for deciding and drafting.
5. The proposals it produces show which rules were applied.

## Rules

- **A learned rule shapes proposals only.** It never changes live content, so it needs no approval; every rule can be edited or deleted at any time (M-31).
- **No similarity threshold.** A fixed top few relevant rules are given, and the model is told to apply a rule only if it fits (D-30).

## Later (beyond the MVP)

- **L-8:** Learn from past decisions as examples too: when drafting, retrieve similar reviewed proposals (with their outcome, reason and final edits) and give them to the model, so plain accepts teach as well, with no rule written. Deferred: rules cover the brief's demo and are easier to see and explain; examples are the scale path (D-30).
- **L-9:** Count how often each rule is applied and how its proposals fared, to spot rules that don't help. Deferred: with a handful of rules the reviewer sees them all.
