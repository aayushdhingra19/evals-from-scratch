# Exporting reviewed conversations

For now use only the synthetic test in `tests/test_export.py`. No real data is needed.

After review, `evals export --out data.jsonl` writes a new file from finished runs.
Each line contains messages in Tally’s chat format. Tool results use the same TOOL:
prefix and user role as the assistant loop. The system message is rebuilt using the
installed prompt version and tools, so use the matching code revision.

Original replies require passing checks and at least one review, with no negative
review. For a rejected conversation, supply `--corrections edits.jsonl` with one
object per line containing trace_id and reply. The replacement is the final reply
only. A person must verify the earlier turns and tool actions before supplying it.
This cannot repair a wrong tool call. Crashes, failed calls, or tool results and
ledgers that cannot be reproduced are skipped.

Only development cases are eligible. Normalized user text with at least 90% sequence
similarity to a held-out conversation or earlier export row is excluded. This heuristic
can miss paraphrases. Check the output for sensitive details before training.

Runs with missing or mismatched tool and prompt fingerprints are skipped.
Question-only reviewers whose names end in `-questions` do not vote on task success.
