# Agent-visible assets

Only reviewed, redacted inputs may be copied into an agent workspace:

- `fixtures/`: upstream outputs, allowlisted per file.
- `instructions/stages/`: stage goals and completion requirements.
- `resources/`: data, environment, local-split, and template guidance.

Declare each asset explicitly in `runtime/agent_space.yaml` with a relative path, title, introduction, read-only flag, and provenance. The builder does not infer visibility from this directory.

Keep oracle, source maps, rubrics, code locators, and scoring gates hidden in `evaluation/`. Do not generate visible inputs from them at runtime. Runs use local train/validation/test splits without remote evaluator helpers or credentials. Log every test access, including optimization uses, and qualify conclusions accordingly.
