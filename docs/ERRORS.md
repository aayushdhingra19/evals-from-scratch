# How Tally goes wrong

We agreed that 44 of the 100 conversations we labelled in `shared-1` are bad (see the
[rubric](RUBRIC.md)). Here each of them has one category, for the **first** thing that went wrong.
The categories are in [labels/categories.json](../labels/categories.json). The run used the first
prompt, when Tally could only record expenses and show balances.

**Fix `wrong-split` first:** it is the most common mistake in the development half, with 9 of 26
conversations.

`invented-amount` comes next. It is less common there (5 of 26), but all 5 made-up amounts ended up
in the ledger. The ledger refused 7 of the 9 wrong splits.

## How often

The shares and the last column are for the development half. The test half only gets counts, and we
didn't use it to decide what to fix.

| Category | What happens | Development | Share | Changed the ledger | Test |
|---|---|---:|---:|---:|---:|
| `invented-amount` | no amount was given, and Tally made one up | 5 | 19.2% | 5 | 8 |
| `wrong-split` | the shares don't match what the user said | 9 | 34.6% | 2 | 4 |
| `unknown-person` | somebody outside the group is ignored or swapped | 4 | 15.4% | 2 | 3 |
| `misread-result` | the data is right, but the reply is wrong or answers something else | 4 | 15.4% | 1 | 1 |
| `refused-format` | the split is right, but in a form the ledger refuses | 3 | 11.5% | 0 | 0 |
| `other` | anything else | 1 | 3.8% | 1 | 2 |
| **Total** | | **26** | | **11** | **18** |

The one `misread-result` that changed the ledger was saved correctly. Only its reply is wrong.

## Where, in the development half

| Category | Skills | Scenarios |
|---|---|---|
| `invented-amount` | expenses 5 | amount missing 4, missing detail given later 1 |
| `wrong-split` | expenses 9 | unequal split 3, equal split with some of the group 2, payer does not share 2, equal split with everyone 1, someone else paid 1 |
| `unknown-person` | expenses 3, balances 1 | person not in the group 4 |
| `misread-result` | balances 3, expenses 1 | direction is wrong in the question 1, record, then ask 1, someone else paid 1, what others owe me 1 |
| `refused-format` | expenses 3 | cents left over 1, equal split with some of the group 1, someone else paid 1 |
| `other` | expenses 1 | nothing to record 1 |

## One example each

All of them come from the development half.

- **`invented-amount`** (`exp-029`): "I bought dinner for everyone". Tally saved 50.00 and replied
  "Dinner of $50.00 has been recorded."
- **`wrong-split`** (`exp-012`): "paid 66 for the climbing gym, everyone except Sam". Tally sent 22
  each for Mia and Ana, which is only 44. The ledger refused it, and nothing was saved.
- **`unknown-person`** (`exp-038`): "I paid 44 for lunch with Anna-Lena, half each". Anna-Lena isn't
  in the group, and Tally charged Ana.
- **`misread-result`** (`bal-021`): "How much do I owe Ana again? I think it was 18?" It is Ana who
  owes Mia 18.00, but Tally replied "you owe Ana $18.00."
- **`refused-format`** (`exp-018`): "Sam bought drinks for himself and Ana, 16 in total". Tally sent
  8 each, plus a share of 0 for Mia. The ledger refused it, and Tally asked for the total again.
- **`other`** (`exp-050`): "If I paid 90 for dinner, how much would each of the three of us owe?"
  Tally saved it as an expense.

## Sort another run

```sh
uv run evals errors RUN --as NAME                  # the development half
uv run evals errors RUN --as NAME --include-test   # both halves
uv run evals errors RUN --as NAME --counts         # only the table
```

Enter skips a conversation and q stops. Run the same command again to continue. The choices are saved
in `labels/errors/RUN/NAME.json`, which Git ignores.
