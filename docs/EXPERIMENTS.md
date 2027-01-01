# Testing two prompts

Run `uv run evals ab` to simulate independent users. No model or real users are involved.
The question is how often the first reply is nonempty, avoids the fallback and has no tool
errors. This measures reliability. An incorrect answer can still pass.

For equal-sized groups and a 50% baseline, the normal approximation uses
`n = ceil(((1.96 sqrt(2m(1-m)) + 0.842 sqrt(a(1-a)+b(1-b))) / (b-a))²)` users per group.
Here a and b are the expected success rates and m is their average. The two quantiles give
a two-sided 5% test with 80% target power. We simulate 5,000 experiments per scenario with
seed 0, using the same continuity-corrected Newcombe interval as the analysis. A difference
counts as significant if the 95% interval excludes zero.

| Absolute lift | Users per group | Total | Significant with no lift | Significant with lift |
| --- | ---: | ---: | ---: | ---: |
| 5 points | 1,565 | 3,130 | 4.52% | 78.88% |
| 10 points | 388 | 776 | 4.92% | 79.74% |

These are approximate planning numbers. Decide the sample size before starting and analyze
once both groups reach it. Repeated testing inflates false positives.

## Plan for a real test

- Use `uv run tally chat --experiment wording --user u123` with an existing ledger.
  Keep a stable unique ID per person. The default is the ledger owner's name, which can
  collide across ledgers. The ID is stored in the local trace, so use a pseudonym.
- The hash of the ID and experiment name selects A (v1) or B (v2). A missing version
  stops that chat. Both prompt versions are available on `main`.
- Run `uv run evals ab wording` to read the local chat log or add `--traces PATH` for a
  combined log in recording order. Only each user's first recorded turn counts. A chat
  that never writes a trace cannot be counted. A positive difference favors B.

Both full reruns are complete. Use the same model, tools and guard setting
in both groups. Choose the five-point target before starting. Collect at least 1,565
distinct users per group (at least 3,130 first chats). Stop when both reach the target,
keeping everyone enrolled through that point. Count only the first recorded turn per
user. Blank replies, either give-up message, verification fallbacks and tool errors
are failures. Check for missing logs and report exclusions. Analyze once at the end,
reporting both rates and the 95% interval for B minus A. If recruitment falls short,
report the shortfall. No real user experiment has been run.
