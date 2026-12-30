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

How well our judge does on 100 conversations we labelled is in [docs/JUDGE.md](docs/JUDGE.md).

If two people label the same run, both should add `--sample 100` to `evals review`. They then get the
same 100 conversations, and the page doesn't show either of them what the checks said. The rules we
label by are in [docs/RUBRIC.md](docs/RUBRIC.md).

## Did the second prompt help?

The first prompt, [v1](src/tally/prompts/v1.md), only lists the tools and the output format. In the
run `shared-1` Tally put a dollar sign on amounts that had no currency, made up a price when it was
missing, and gave up when the tool refused its split. [v2](src/tally/prompts/v2.md) has rules for
these cases and six short examples. The model, the tools and the 124 cases are the same.

We wrote v2 by reading the failures in one half of the cases, and tried six drafts on that half. The
other half was played with v2 once, after the text was final, so that is the half to look at:

| Cases | v1 | v2 | fixed | broken | difference, 95% interval |
|---|---|---|---|---|---|
| the half v2 was written on (60) | 23 | 52 | 31 | 2 | +48 points, +35 to +62 |
| the other half (64) | 29 | 54 | 31 | 6 | +39 points, +23 to +55 |
| all (124) | 52 | 106 | 62 | 8 | +44 points, +32 to +54 |

McNemar's test gives p < 0.001 for each row. A good part of the gain is the currency sign, though.
If we leave out the checks that only look at wording, the other half goes from 43 to 54 of 64 (18
fixed, 7 broken, +2 to +31 points, p = 0.04). That is still better, but much less certain.

v2 also has a price. The prompt is about 1,200 tokens long where v1 had 340, so less of a conversation
fits into the model's 4,096, and this run took about 50% more model time. In the half we worked on
it still charged Ana for a lunch with Anna-Lena. It also got a simple pizza split wrong that v1 had
right, and blamed the user for the numbers.

The runs are in `runs/shared-1` and `runs/prompt-v2`. For the table we graded `shared-1` again with
today's checks. Its stored results are from before the last change to a check and say 51.
`tally chat` still starts with v1; add `--prompt v2` to try the other one.

### With corrections and settling up

Since then Tally got tools to change and delete expenses, record repayments and suggest payments,
and there are 37 cases for them. Every prompt now lists seven tools instead of two, so we played
both prompts again on all 161 cases, without the guard: `runs/all-tools-v1` and
`runs/all-tools-v2`. v2 was written before these tools existed, and the half of the old cases it had
never seen has been used once already.

| Cases | v1 | v2 | fixed | broken | difference, 95% interval | McNemar |
|---|---|---|---|---|---|---|
| the half v2 wasn't written on (84) | 35 | 56 | 32 | 11 | +25 points, +11 to +39 | p = 0.002 |
| the half v2 was worked on (77) | 32 | 55 | 31 | 8 | +30 points, +16 to +44 | p < 0.001 |
| all (161) | 67 | 111 | 63 | 19 | +27 points, +17 to +37 | p < 0.001 |
| balances (39) | 10 | 31 | 22 | 1 | +54 points, +36 to +69 | p < 0.001 |
| expenses (85) | 39 | 69 | 38 | 8 | +35 points, +21 to +48 | p < 0.001 |
| corrections (12) | 0 | 1 | 1 | 0 | +8 points, 0 to +25 | p = 1 |
| settle (25) | 18 | 10 | 2 | 10 | -32 points, -56 to -8 | p = 0.04 |
| the 37 new cases | 18 | 11 | 3 | 10 | -19 points, -38 to 0 | p = 0.09 |
| the 37, the half v2 wasn't written on (20) | 10 | 5 | 1 | 6 | -25 points, -50 to 0 | p = 0.13 |

The first row is much weaker without the checks that only look at wording: 52 against 56 of 84
(17 fixed, 13 broken, -8 to +18 points, p = 0.58). On the new cases v2 does worse with or without
them. One reason is its rule to call the user "you": in 8 repayment cases v2 put "you" into the tool
call as a name, and the ledger rejected it. v1 never did. Neither prompt can really correct an
expense, because Tally rarely looks up the expenses first and often asks the user for an id.

The settle check wants a call to `suggest_payments`. In `settle-22` and `settle-24`, v2 read the
balances and named the right transfers, and the check still fails both. The numbers above count them
as failures. Counted as passes, v2 would have 12 of the 25 settle cases and 57 of the 84.

On the 124 old cases the new tools made no clear difference: v1 went from 52 to 49 and v2 from 106
to 100.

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
| Checks in code | run and compare, test cases ([#10](https://github.com/aayushdhingra19/evals-from-scratch/pull/10)) | checks as a guard while Tally runs ([#3](https://github.com/aayushdhingra19/evals-from-scratch/issues/3)) |
| People and a judge | review page ([#11](https://github.com/aayushdhingra19/evals-from-scratch/pull/11)), judge ([#12](https://github.com/aayushdhingra19/evals-from-scratch/pull/12)) | failure categories ([#4](https://github.com/aayushdhingra19/evals-from-scratch/issues/4)), second judge ([#5](https://github.com/aayushdhingra19/evals-from-scratch/issues/5)) |
| After that | [second version of the prompt](src/tally/prompts/v2.md) | history of runs ([#6](https://github.com/aayushdhingra19/evals-from-scratch/issues/6)), A/B test ([#7](https://github.com/aayushdhingra19/evals-from-scratch/issues/7)), training data ([#8](https://github.com/aayushdhingra19/evals-from-scratch/issues/8)) |
| Both | label the same conversations ([#9](https://github.com/aayushdhingra19/evals-from-scratch/issues/9)) | label the same conversations |

## Development

```sh
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

MIT license.
