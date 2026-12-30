# Reviewing clarification questions

The questions prompt looks only at what Tally asks back. It considers the information
available at that point in the conversation. The selector looks for a question mark
or a short list of requests for information. Indirect requests can be missed, and a
quoted question can be included. Check the selection before interpreting any rates.

Use only invented conversations during development. The scripted test runs with
`uv run pytest -q tests/test_questions.py`. It checks the interface, not judge accuracy.

After independent review is complete, the command pattern for a dedicated review is
`evals judge RUN --version questions --split dev`. For agreement use
`evals agree RUN --judge questions-qwen3.5-9b --with NAME-questions --split dev`.
Use a review specifically about the quality of questions. General task success and
automatic checks measure other things. Reserve the test split for final measurement.
No accuracy estimates are available yet.

Run `evals review shared-1 --as NAME --questions` to save question quality in
`labels/NAME-questions.jsonl`. This leaves the original task labels untouched.
Keep issue #5 open until independent question reviews and test split results are available.
