# How far can the judge be trusted?

We both labelled 100 conversations of the run `shared-1` and settled the five we disagreed on
([RUBRIC.md](RUBRIC.md)). The judge, `qwen3.5-9b`, then read the same 100 without seeing a label or
an expected answer. This page says how often it agreed with us.

The cases are divided into two halves. We changed the prompt on the development half, 46
conversations, and measured it on the test half, 54 conversations, once at the end.

## Results

"Bad caught" is the share of our bad conversations that the judge fails. "Good passed" is the share
of our good ones that it passes. In brackets: the count and the 95% interval.

| Half | Prompt | Bad caught | Good passed | Agrees with us |
|---|---|---|---|---|
| development | v2 | 42% (11 of 26, 26 to 61%) | 100% (20 of 20, 84 to 100%) | 67% (31 of 46) |
| development | v3 | 96% (25 of 26, 81 to 99%) | 95% (19 of 20, 76 to 99%) | 96% (44 of 46) |
| test | v2 | 61% (11 of 18, 39 to 80%) | 100% (36 of 36, 90 to 100%) | 87% (47 of 54) |
| test | v3 | 78% (14 of 18, 55 to 91%) | 89% (32 of 36, 75 to 96%) | 85% (46 of 54) |

Quote the test rows. On the development half v3 looked far better than v2, but we wrote it while
reading those conversations, and on the test half the gain is gone. v3 was right on 4 conversations
where v2 was wrong, and wrong on 5 where v2 was right, so we can't tell them apart (exact McNemar
test, p = 1.0). v3 catches 3 more of the bad conversations and pays for it by failing 4 good ones.
v2 failed none of the good ones.

So v2 stays the default of `evals judge`. v3 is there with `--version v3`, for when a missed failure
costs more than reading a good conversation once more.

Before we discussed the five, each of us had labels of our own. This is how often each prompt agreed
with those on the test half:

| Prompt | Aayush | Anamika |
|---|---|---|
| v2 | 48 of 54 | 49 of 54 |
| v3 | 47 of 54 | 46 of 54 |

The two of us agreed on 95 of all 100.

## What changed in v3

Most of the failures that v2 missed on the development half were alike. Tally tried to save an
expense, the ledger refused it, and Tally apologised and asked again for something it had already
been told. v2 took that for a sensible question. In v3 the judge first writes down which amount the
user said, what was missing from the request and what was saved, and only then gives its verdict. v3
also has the rule for a payer nobody named: assuming the user is fine if the reply says so.

## Keep in mind

- The test half has only 18 bad conversations, so the intervals for the bad ones are wide.
- The reasons for our labels on the test half were visible while v3 was being written. The prompt
  was written from the development conversations and the rules in RUBRIC.md, but the test half was
  not completely unseen.
- On the development half v3 failed one good conversation because the reply said that the payer
  "owes" their own share. Rewording the prompt didn't help.
- The v3 prompt is long. A conversation of more than about 900 tokens doesn't fit into the context
  any more and isn't judged. The longest one in `shared-1` has 505.
- Both prompts have been measured on the test half now. Another version needs new conversations
  for a fair test.

## Repeat it

The verdicts are in `runs/shared-1/`, so this needs no model:

```sh
uv run evals agree shared-1 --judge v2-qwen3.5-9b --with aayush --split test
```

Use `v3-qwen3.5-9b` for the other prompt. The command compares with one person's labels. For the
first table we used the agreed ones, which differ from Aayush's only at position 38.
