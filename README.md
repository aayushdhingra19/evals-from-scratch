# Evals from scratch

This is where we build the evals for a small language-model product from scratch. We go step by step
through Hamel Husain's post
[*Your AI Product Needs Evals*](https://hamel.dev/blog/posts/evals/).

The product is called Tally. You tell it "I paid 90 for groceries, split it with everyone", it writes
that down, and later you can ask who owes whom. It uses a 3 GB model that runs on an ordinary
computer, so you don't need an API key. The code that measures it is plain Python with no eval
framework.

## Try it

You need [uv](https://docs.astral.sh/uv/) and a C++ compiler. The first command compiles llama.cpp,
which takes a few minutes, and the second downloads the model once (3 GB, into `.tally/`).

```sh
uv sync
uv run tally download
uv run tally chat --me Mia --people Mia,Sam,Ana --trace
```

With `--trace` you also see the tool calls. Tally keeps the ledger in `.tally/ledger.json`, so next
time `uv run tally chat` is enough and you can leave out the names.

## Measure it

```sh
uv run evals cases                    # the test cases, by skill and scenario
uv run evals run first                # play them all with the model, and grade the results
uv run evals show first --failed      # read what went wrong
uv run evals grade first              # after changing a check: grade again, without the model
uv run evals compare first second     # what a change fixed and broke, and whether it could be chance
```

You can stop a run with Ctrl-C and type the same command later to continue it. `uv run evals --help`
lists every command.

A check in code only catches mistakes that somebody thought of when writing it. To find the others we
read the conversations and label them good or bad. A second, larger model then judges the same
conversations, and we measure how often it agrees with us:

```sh
uv run evals review first --as mia    # read the conversations in the browser, label them good or bad
uv run tally download qwen3.5-9b      # the judge: a larger model (6 GB)
uv run evals judge first              # it reads half of the cases; --split test is the other half
uv run evals agree first --judge v2-qwen3.5-9b --with mia     # does it judge like Mia?
uv run evals agree first --person mia --with sam              # and do two people agree?
```

If two people label the same run, both should add `--sample 100` to `evals review`. They then get the
same 100 conversations, and the page doesn't show either of them what the checks said.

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

Where we can, a check compares what ended up in the ledger, because that can be compared exactly and
the wording of a reply can't. If Tally crashes in the middle of a conversation, the case counts as
failed. Leaving it out would make the run look better than it was.

Two runs are compared case by case, with a 95% interval and an exact McNemar test. The tests of this
repo never load a model. They play prepared outputs, so CI is done in seconds.

## Who builds what

There are two of us, and we work at the same time. Each of us has features at every level of the
article. How we split the work, and where new things go, is in
[docs/WORKING-TOGETHER.md](docs/WORKING-TOGETHER.md).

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
