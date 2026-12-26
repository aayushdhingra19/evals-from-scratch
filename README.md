# Evals from scratch

An evaluation system for a small language-model product, built step by step after Hamel Husain's
[*Your AI Product Needs Evals*](https://hamel.dev/blog/posts/evals/).

The product is **Tally**, an assistant that keeps track of shared expenses ("I paid 90 for groceries,
split it with everyone"). It runs on a 3 GB model on an ordinary computer, without an API key.
Everything that measures it is plain Python, written here instead of taken from a framework.

## Try it

You need [uv](https://docs.astral.sh/uv/) and a C++ compiler. The first command compiles llama.cpp,
which takes a few minutes. The second downloads the model once (3 GB, into `.tally/`).

```sh
uv sync
uv run tally download
uv run tally chat --me Mia --people Mia,Sam,Ana --trace
```

`--trace` shows the tool calls. The ledger is kept in `.tally/ledger.json`, so the next
`uv run tally chat` needs no names.

## Measure it

```sh
uv run evals cases                    # the test cases, by skill and scenario
uv run evals run first                # play them all with the model, and grade the results
uv run evals show first --failed      # read what went wrong
uv run evals grade first              # after changing a check: grade again, without the model
uv run evals compare first second     # what a change fixed and broke, and whether it could be chance
```

A run can be stopped with Ctrl-C at any time. The same command continues it.
`uv run evals --help` lists every command.

Checks in code only find what somebody thought of before. For the rest, people read the conversations,
and a second model learns to judge like them:

```sh
uv run evals review first --as mia    # read the conversations in the browser, label them good or bad
uv run tally download qwen3.5-9b      # the judge: a larger model (6 GB)
uv run evals judge first              # it reads half of the cases; --split test is the other half
uv run evals agree first --judge v2-qwen3.5-9b --with mia     # does it judge like Mia?
uv run evals agree first --person mia --with sam              # and do two people agree?
```

When two people label the same run, both add `--sample 100` to `evals review`. They get the same
100 conversations, and the page never shows them what the checks say.

## How it works

```
what the user says
      |
      v
  tally.assistant  <-->  local model      each step is a tool call or a reply, as JSON
      |
      v
  tally.skills  -->  tally.ledger         tools change the ledger; amounts are whole cents
      |
      v
    trace                                 what was said, called, replied, and the ledger
      |                                   before and after
      +-->  checks in code                needs an expected answer
      +-->  a person                      reads and labels it
      +-->  a second model as judge       for conversations without an expected answer
```

- **Checks look at the ledger, not at the wording.** What was stored can be compared exactly.
- **A crash counts as a failed case.** Leaving it out would make a run look better than it is.
- **Runs are compared case by case**, with a 95% interval and an exact McNemar test.
- **Tests never load a model.** Prepared outputs take its place, so CI needs only seconds.

## Who builds what

Two people build this in parallel, each with features that go through all levels of the article.
[docs/WORKING-TOGETHER.md](docs/WORKING-TOGETHER.md) explains the split and where new things go.

| Part | Aayush | Anamika |
|---|---|---|
| The assistant | record expenses, who owes whom | settle up ([#1](https://github.com/aayushdhingra19/evals-from-scratch/issues/1)), correct and delete ([#2](https://github.com/aayushdhingra19/evals-from-scratch/issues/2)) |
| Checks in code | run and compare ([#11](https://github.com/aayushdhingra19/evals-from-scratch/pull/11)), test cases ([#10](https://github.com/aayushdhingra19/evals-from-scratch/pull/10)) | checks as a guard while Tally runs ([#3](https://github.com/aayushdhingra19/evals-from-scratch/issues/3)) |
| People and a judge | review page ([#12](https://github.com/aayushdhingra19/evals-from-scratch/pull/12)), judge ([#13](https://github.com/aayushdhingra19/evals-from-scratch/pull/13)) | failure categories ([#4](https://github.com/aayushdhingra19/evals-from-scratch/issues/4)), second judge ([#5](https://github.com/aayushdhingra19/evals-from-scratch/issues/5)) |
| After that | second version of the prompt | history of runs ([#6](https://github.com/aayushdhingra19/evals-from-scratch/issues/6)), A/B test ([#7](https://github.com/aayushdhingra19/evals-from-scratch/issues/7)), training data ([#8](https://github.com/aayushdhingra19/evals-from-scratch/issues/8)) |
| Both | label the same conversations ([#9](https://github.com/aayushdhingra19/evals-from-scratch/issues/9)) | label the same conversations |

## Development

```sh
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

MIT license.
