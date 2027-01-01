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
We also sorted the 44 bad ones by what went wrong first. The counts and an example of each mistake
are in [docs/ERRORS.md](docs/ERRORS.md).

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
`tally chat` and `evals run` use v3 now, which is described below. Add `--prompt v1` or
`--prompt v2` for an older one.

### With corrections and settling up

Since then Tally got tools to change and delete expenses, record repayments and suggest payments,
and there are 37 cases for them. Every prompt now lists seven tools instead of two, so we played
both prompts again on all 161 cases, without the guard: `runs/all-tools-v1` and
`runs/all-tools-v2`. v2 was written before these tools existed, and the half of the old cases it had
never seen has been used once already.

| Cases | v1 | v2 | fixed | broken | difference, 95% interval | McNemar |
|---|---|---|---|---|---|---|
| the half v2 wasn't written on (84) | 35 | 57 | 33 | 11 | +26 points, +12 to +40 | p = 0.001 |
| the half v2 was worked on (77) | 32 | 56 | 31 | 7 | +31 points, +17 to +45 | p < 0.001 |
| all (161) | 67 | 113 | 64 | 18 | +29 points, +18 to +39 | p < 0.001 |
| balances (39) | 10 | 31 | 22 | 1 | +54 points, +36 to +69 | p < 0.001 |
| expenses (85) | 39 | 69 | 38 | 8 | +35 points, +21 to +48 | p < 0.001 |
| corrections (12) | 0 | 1 | 1 | 0 | +8 points, 0 to +25 | p = 1 |
| settle (25) | 18 | 12 | 3 | 9 | -24 points, -48 to 0 | p = 0.15 |
| the 37 new cases | 18 | 13 | 4 | 9 | -14 points, -32 to +5 | p = 0.27 |
| the 37, the half v2 wasn't written on (20) | 10 | 6 | 2 | 6 | -20 points, -45 to +5 | p = 0.29 |

The first row is much weaker without the checks that only look at wording: 52 against 57 of 84
(18 fixed, 13 broken, -7 to +19 points, p = 0.47). On the new cases v2 does worse with or without
them. One reason is its rule to call the user "you": in 8 repayment cases v2 put "you" into the tool
call as a name, and the ledger rejected it. v1 never did. Neither prompt can really correct an
expense, because Tally rarely looks up the expenses first and often asks the user for an id.

We regraded both saved runs after removing the requirement to call `suggest_payments`.
The check now accepts correct transfers from balances as long as the ledger stays unchanged.
Two v2 outcomes changed from fail to pass. All other outcomes stayed the same.

On the 124 old cases the new tools made no clear difference: v1 went from 52 to 49 and v2 from 106
to 100.

### A third prompt for the new tools

[v3](src/tally/prompts/v3.md) was written with all seven tools in place. It starts with which request
needs which tool, tells Tally to look up the expenses itself before changing one, and has new
examples for payments, corrections and settling up. The run is `runs/all-tools-v3`, again with all
161 cases, no guard and today's checks:

| Cases | v2 | v3 | fixed | broken | difference, 95% interval | McNemar |
|---|---|---|---|---|---|---|
| the half v3 wasn't written on (84) | 57 | 69 | 17 | 5 | +14 points, +4 to +25 | p = 0.02 |
| the half v3 was written on (77) | 56 | 68 | 17 | 5 | +16 points, +4 to +27 | p = 0.02 |
| all (161) | 113 | 137 | 34 | 10 | +15 points, +7 to +23 | p < 0.001 |
| balances (39) | 31 | 36 | 5 | 0 | +13 points, +3 to +23 | p = 0.06 |
| expenses (85) | 69 | 71 | 11 | 9 | +2 points, -8 to +13 | p = 0.82 |
| corrections (12) | 1 | 8 | 7 | 0 | +58 points, +33 to +83 | p = 0.02 |
| settle (25) | 12 | 22 | 11 | 1 | +40 points, +16 to +60 | p = 0.006 |
| the 37 new cases, the half v3 wasn't written on (20) | 6 | 16 | 10 | 0 | +50 points, +30 to +70 | p = 0.002 |
| the 124 old cases, the half v3 wasn't written on (64) | 51 | 53 | 7 | 5 | +3 points, -8 to +14 | p = 0.77 |

So the gain is in corrections and settling up. On the old cases of the unseen half we can't tell v2
and v3 apart. Leaving out the checks on wording changes the first row very little (57 against 70).
v1 has 35 in the first row and 67 overall.

We tried about 60 drafts on one half of the cases and played the final text once on the other half.
That half had already been used to measure v2, so it isn't fresh any more. The next prompt should be
measured on new cases.

v3 makes one kind of mistake more often than v2. When v2 fails, the ledger usually stays as it was.
v3 acts more, and 13 of its 24 failures changed the ledger, against 7 of 48 with v2. In 5 of 15
cases with somebody outside the group it recorded something anyway (v2: 1). In `corrections-08` the
user asks to delete a taxi that was never recorded, and Tally deletes the dinner. The reply does
name the dinner, but it should have said that there is no taxi.

The prompt is also longer, about 2,700 tokens with the tools for a group of three, where v2 has 1,500
and v1 has 700. The model's context is 4,096 tokens and 400 of them are kept for the answer, so about
1,000 are left for the conversation. The run took 24% more model time than the one with v2. Before
comparing them we replayed 20 conversations of `all-tools-v2` on the computer that played v3, and all
20 came out the same.

## Checking replies before sending them

With `--guard`, Tally checks each reply before the user sees it. If a check fails, the model gets one
chance to rewrite the reply. If that fails too, Tally sends a fixed sentence. We played all 161 cases
with v1 and the guard (`runs/guard-v1-dbb1c04`) and compared them with `runs/all-tools-v1`, which has
the same model, prompt, tools and code. Both runs are graded with the same checks.

| Cases | Checks | Without guard | With guard | Fixed | Broken | Difference, 95% interval | McNemar |
|---|---|---:|---:|---:|---:|---|---|
| all (161) | all | 67 | 96 | 29 | 0 | +18 points, +12 to +24 | p < 0.001 |
| all (161) | without wording | 97 | 96 | 6 | 7 | -1 point, -5 to +4 | p = 1 |
| test half (84) | all | 35 | 54 | 19 | 0 | +23 points, +14 to +32 | p < 0.001 |
| test half (84) | without wording | 52 | 54 | 5 | 3 | +2 points, -5 to +10 | p = 0.73 |

So the score goes from 67 to 96, but from 97 to 96 without the checks that only look at wording. We
can't say that Tally gets more tasks right with the guard.

The intervals and p-values compare the two runs. They are not the effect of the guard alone, because
the runs also differ where the guard did nothing. The 29 fixed cases ended like this:

| What happened | Cases |
|---|---:|
| The model rewrote a reply and it passed the checks | 13 |
| Tally said "Sorry, I could not verify my reply." | 3 |
| Tally said that it could not finish, but a part is recorded already | 7 |
| The guard did not step in | 6 |

The last 6 can't be credited to the guard. In each of them the model had already written something
else before the guard had anything to react to. That isn't rare: the guard stayed out of 121
conversations, and 41 of them have different replies or tool calls in the two runs. The guard only
acts after a check fails, and the model runs at temperature 0 with a fixed seed, so we expected them
to be the same. The guarded run was also about twice as slow on those conversations, which suggests
a different computer, and small differences in the arithmetic can change what the model writes. The
run files don't record the computer, so we can't tell whether that is the reason. To measure the
guard alone, both runs would have to come from the same computer and setup.

A fallback is not a corrected answer either. It passes when nothing in it is wrong, even if the user
got no answer. The guard stepped in 40 times: 15 rewrites passed its checks, and 25 times Tally sent
a fallback. In 12 of those 25, something had already been saved.

The model took 1,813 seconds without the guard and 4,468 with it. Most of that is the slower run. If
we scale the first run by the ratio in the 121 conversations without the guard stepping in (2.16),
the guard itself costs an estimated 546 seconds, or 3.4 per case.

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
| After that | [second](src/tally/prompts/v2.md) and [third](src/tally/prompts/v3.md) version of the prompt | history of runs ([#6](https://github.com/aayushdhingra19/evals-from-scratch/issues/6)), A/B test ([#7](https://github.com/aayushdhingra19/evals-from-scratch/issues/7)), training data ([#8](https://github.com/aayushdhingra19/evals-from-scratch/issues/8)) |
| Both | label the same conversations ([#9](https://github.com/aayushdhingra19/evals-from-scratch/issues/9)) | label the same conversations |

## Development

```sh
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

MIT license.
