import re

from evals.cases import load_cases
from tally.assistant import load_prompt


def _plain(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.lower()))


def test_examples_in_tallys_prompts_are_not_test_cases():
    said = {_plain(text) for case in load_cases() for text in case.turns}
    for version in ("v1", "v2", "v3"):
        examples = re.findall(r"^User: (.*)$", load_prompt(version), re.MULTILINE)
        assert not said & {_plain(example) for example in examples}
