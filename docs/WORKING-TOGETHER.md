# Working together

We are two people working on this at the same time, and neither of us should have to wait for the
other. That's why nobody owns a layer. Each of us takes whole features, and a feature usually needs
some work on the assistant, its test cases, the review of traces and the measurements.

## Who builds what

| Part | Aayush | Anamika |
|---|---|---|
| **The assistant** | record expenses, answer who owes whom | settle up, correct and delete expenses |
| **Level 1: checks in code** | suites for expenses and balances, `evals run`, `evals compare`, test cases from templates | suites for settling and corrections, checks as a guard while the assistant runs |
| **Level 2: people and a judge** | page for reading and labelling traces, the judge, how far to trust it | sorting failures into categories, a second judge for clarifying questions |
| **Level 3 and after** | second version of the prompt, measured against the first | history of all runs, A/B test, training data from reviewed traces |
| **Both** | label the same traces, then compare | label the same traces, then compare |

Everything that is still open has an [issue](https://github.com/aayushdhingra19/evals-from-scratch/issues).

## How we stay out of each other's way

Almost everything you add is a new file, and the code finds it by itself. There is no list where you
have to register it.

| To add | Create | Found by |
|---|---|---|
| something Tally can do | `src/tally/skills/<name>.py` with `TOOLS` | `tally.skills.all_tools` |
| test cases for it | `src/evals/suites/<name>/cases.jsonl` | `evals.cases.load_cases` |
| checks only it needs | `src/evals/suites/<name>/checks.py` with `@check` functions | `evals.cases.load_cases` |
| a command `evals <name>` | `src/evals/commands/<name>.py` with `HELP`, `add_arguments`, `run` | `evals.cli` |
| a version of the prompt | `src/tally/prompts/<version>.md` | `tally.assistant.load_prompt` |
| your labels | `labels/<your name>.jsonl`, written by the review page | `evals.labels` |

We may both need to change `ledger.py`, `checks.py` or `traces.py`. If you do, keep the change small
and merge it first, in a pull request of its own.

## Rules

- Every feature gets its own branch and pull request. The other person can review it but doesn't have
  to.
- Before merging, `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .` have to
  pass. CI runs the same three.
- Tests never load a real model. Use `tests/helpers.py`, which plays prepared outputs.
- A new tool changes the prompt of every conversation, so run all suites again after adding one.
- Your labels are your own judgement. Read and label every conversation yourself, and don't look at
  the other person's labels until you have both finished.
- A label only stores the name of the run and the case. When we both label a run, one of us makes it
  and shares the files. If we each made our own under the same name, we would be labelling different
  conversations.
