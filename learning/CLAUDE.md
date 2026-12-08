# Learning from feedback

- **Owns:** turning a reviewer's reject or edit into a short rule, keeping rules free of duplicates and contradictions, and giving the relevant rules to the model when proposals are drafted (part D of the brief). Spec: `spec.md` here.
- **Status:** product spec approved; technical spec, tests and code not written yet. The code's location is decided in the technical spec (it serves the write side, so expect it under `src/knowledge_brain/maintenance/`).
- **Rules that hold:** a rule shapes proposals only, never live content; it is saved at once with a notice to edit or delete; only relevant rules reach the prompt; no similarity threshold (D-30).
- **Sources behind the design:** listed in `docs/design.md`, D-30.
