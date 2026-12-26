# Working together

Two people build this, at the same time, without waiting for each other. Nobody owns a layer. Each
of us builds features that go through several of them: the assistant, its tests, the review of
traces, and the measurements.

## Who builds what

| Part | Aayush | Anamika |
|---|---|---|
| **The assistant** | record expenses, answer who owes whom | settle up, correct and delete expenses |
| **Level 1: checks in code** | suites for expenses and balances, `evals run`, `evals compare`, test cases from templates | suites for settling and corrections, checks as a guard while the assistant runs |
| **Level 2: people and a judge** | page for reading and labelling traces, the judge, how far to trust it | sorting failures into categories, a second judge for clarifying questions |
| **Level 3 and after** | second version of the prompt, measured against the first | history of all runs, A/B test, training data from reviewed traces |
| **Both** | label the same traces, then compare | label the same traces, then compare |

Every open part is an [issue](https://github.com/aayushdhingra19/evals-from-scratch/issues).

## Why we do not get in each other's way

New things are new files. The code finds them by itself, there is no list to add them to.

| To add | Create | Found by |
|---|---|---|
| something Tally can do | `src/tally/skills/<name>.py` with `TOOLS` | `tally.skills.all_tools` |
| test cases for it | `src/evals/suites/<name>/cases.jsonl` | `evals.cases.load_cases` |
| checks only it needs | `src/evals/suites/<name>/checks.py` with `@check` functions | `evals.cases.load_cases` |
| a command `evals <name>` | `src/evals/commands/<name>.py` with `HELP`, `add_arguments`, `run` | `evals.cli` |
| a version of the prompt | `src/tally/prompts/<version>.md` | `tally.assistant.load_prompt` |
| your labels | `labels/<your name>.jsonl`, written by the review page | `evals.labels` |

Files that both of us may need to change (`ledger.py`, `checks.py`, `traces.py`): keep the change
small and merge it as its own pull request first.

## Rules

- One branch and one pull request per feature. The other person may review it, but does not have to.
- `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .` pass before merging. CI
  checks the same.
- Tests never load a real model. `tests/helpers.py` plays prepared outputs instead.
- A new tool changes the prompt of every conversation. After adding one, run all suites again,
  not only the new one.
- Labels are a person's own judgement. Do not generate them and do not look at each other's first.
- A label names its conversation by run and case. So one of us makes the run that both label, and
  shares its files. Two runs with the same name hold different conversations.
