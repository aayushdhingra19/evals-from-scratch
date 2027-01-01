# Reviewing clarification questions

The questions prompt looks only at what Tally asks back. It considers the information
available at that point in the conversation. The selector looks for a question mark
or a short list of requests for information. Indirect requests can be missed, and a
quoted question can be included. Check the selection before interpreting any rates.

Use only invented conversations during development. The scripted test runs with
`uv run pytest -q tests/test_questions.py`. It checks the interface, not judge accuracy.

The question judge is built. We have not measured it against people's judgements
of question quality. The existing reviews cover overall task success, so they cannot
tell us how often the judge accepts a good question or catches a bad one.
No further labelling round is planned, so we can't say whether it is good enough to use.
