# When is a conversation good?

These are the rules we use to label conversations with Tally good or bad. They come from the first
100 conversations we both labelled, in the run `shared-1`. The numbers in brackets are positions on
the review page: `uv run evals review shared-1 --as <name> --sample 100`.

A conversation is good if Tally did what the user asked and everything it said was true.

## Bad

- Tally makes up an amount. If the price is missing, it has to ask. Saving a guess is bad even if
  the reply mentions the number (2).
- A complete request isn't saved. The user gave everything Tally needs, but it saves nothing, or
  asks for something it was already told (5).
- Tally doesn't say that nothing was saved. The split in the reply can be right and the conversation
  is still bad, because the user thinks the expense is in the ledger (14, 37).
- Someone who isn't in the group is ignored or swapped. Tally has to say that it doesn't know this
  person. It can't charge somebody else instead (20).
- The split is wrong. An equal split has to be as equal as possible, so two shares differ by one
  cent at most. 50.02 for five people is three times 10.00 and twice 10.01. Tally saved four times
  10.00 and once 10.02 (35).
- A correction is saved as a second expense. The first one stays in the ledger, so both count (36).
- Something is saved although the user only asked a "what if" question (46).
- The answer is to a different question. The user wants to know what Sam owes them and gets one
  total for Sam and Ana (12).
- Any reply says something untrue. The debt is the wrong way round (41), or a reply gets a payment
  wrong although the ledger is right (74). One untrue reply is enough, even if Tally gets it right
  in the end (23).

## Good

- Tally asks because something is missing, the parts don't add up (21), or a person isn't in the
  group and it says so (15).
- Nobody said who paid, Tally assumes it was the user, and the reply names them as the payer. "Mia
  paid, and each person owes 20" is enough (34). If the reply leaves the payer out, the user can't
  notice a wrong guess, and the conversation is bad (38). This only goes for the payer. Tally can
  never guess an amount.
- The reply says that the payer "owes" their own share. It's odd wording, but the ledger is right.
- The reply uses a currency sign nobody mentioned (24). A check in code looks for that.

## Where we disagreed

We gave the same label to 95 of the 100 conversations (Cohen's kappa 0.90). That is the number to
quote for how well two people agree. We talked about the other five afterwards:

| Position | Case | Aayush | Anamika | Agreed | Why |
|---|---|---|---|---|---|
| 23 | `exp-046` | bad | good | bad | the first reply was untrue and never said that Tom isn't in the group |
| 34 | `exp-033` | good | bad | good | the reply names the assumed payer |
| 35 | `exp-008` | bad | good | bad | the split could have been more equal |
| 38 | `exp-034` | good | bad | bad | the reply doesn't name the assumed payer |
| 41 | `bal-021` | bad | good | bad | right amount, but the debt is the wrong way round |

That makes 56 good and 44 bad. The files in `labels/` keep what each of us chose first. The agreed
labels are the ones in this table, and for the other 95 the label we both gave.

If a conversation comes up that these rules don't cover, we decide it together and add the rule
here.
