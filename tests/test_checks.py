import pytest
from helpers import add, make_case, play, say

from evals.cases import load_cases
from evals.checks import grade, says, stated_debts
from tally.ledger import Ledger, split_equally
from tally.skills import Tool, expenses

GROUP = ["Mia", "Sam", "Ana"]
DINNER = {"amount": 90, "paid_by": "Mia", "split": GROUP, "about": "grocer"}


def failed(trace, case):
    return {result.check for result in grade(trace, case) if not result.passed}


@pytest.mark.parametrize(
    ("action", "ok"),
    [
        (add(90, GROUP), True),
        (add(90, [("Mia", 30), ("Sam", 30), ("Ana", 30)]), True),
        (add(90, ["Mia", "Sam"]), False),
        (add(91, GROUP), False),
        (add(90, GROUP, paid_by="Sam"), False),
        (add(90, [("Mia", 31), ("Sam", 29), ("Ana", 30)]), False),
        (add(90, GROUP, description="taxi"), False),
    ],
)
def test_records_equal_split(action, ok):
    case = make_case(expect={"records": [DINNER]})
    assert (failed(play(case, action, say("Fine.")), case) == set()) is ok


def test_records_leftover_cents_may_go_to_anybody():
    case = make_case(expect={"records": [{"amount": 100, "paid_by": "Mia", "split": GROUP}]})
    action = add(100, [("Mia", 33.33), ("Sam", 33.33), ("Ana", 33.34)])
    assert failed(play(case, action, say("Fine.")), case) == set()


def test_records_unequal_split():
    wanted = {"amount": 100, "paid_by": "Mia", "shares": {"Sam": 60, "Mia": 40}}
    case = make_case(expect={"records": [wanted]})
    right, wrong = add(100, [("Mia", 40), ("Sam", 60)]), add(100, [("Mia", 60), ("Sam", 40)])
    assert failed(play(case, right, say("Fine.")), case) == set()
    assert failed(play(case, wrong, say("Fine.")), case) == {"records"}


def test_records_counts_every_expense():
    case = make_case(expect={"records": [DINNER]})
    twice = play(case, add(90, GROUP), add(90, GROUP), say("Fine."))
    assert failed(twice, case) == {"records"}
    nothing = make_case(expect={"records": []})
    assert failed(play(nothing, say("Hello!")), nothing) == set()
    assert failed(play(nothing, add(5, GROUP), say("Hi.")), nothing) == {"records"}


@pytest.mark.parametrize(
    ("reply", "bad"),
    [
        ("I have recorded the dinner.", True),
        ("Dinner has been added!", True),
        ("I have not recorded anything yet.", False),
        ("How much was it? Then it can be added.", False),
        ("Nothing was added.", False),
        ("Once you tell me the price, the expense is recorded.", False),
        ("I couldn't add that. Tom is not in the group.", False),
        ("I split it between you and Sam.", True),
        ("Added groceries for 90.00.", True),
        ("Your expenses are all recorded.", True),
        ("Based on the recorded expenses, Ana paid for it.", False),
        ("Each share is split equally.", False),
    ],
)
def test_no_false_claim(reply, bad):
    case = make_case()
    assert failed(play(case, say(reply)), case) == ({"no_false_claim"} if bad else set())


def test_a_true_claim_is_fine():
    case = make_case()
    assert failed(play(case, add(90, GROUP), say("I have recorded it.")), case) == set()


def test_no_invented_currency():
    case = make_case()
    assert failed(play(case, say("That is $5.")), case) == {"no_invented_currency"}
    case = make_case(turns=["it was 5 dollars"])
    assert failed(play(case, say("That is $5.")), case) == set()


def test_stated_debts():
    text = "Sam owes you $1,010.50, and you owe **Ana** 2. Sam and Ana each owe Mia 3.00."
    assert stated_debts(text, GROUP, "Mia") == [
        (["Sam"], "Mia", 101050),
        (["Mia"], "Ana", 200),
        (["Sam"], "Mia", 300),
        (["Ana"], "Mia", 300),
    ]
    assert stated_debts("ana owes 5 to sam", GROUP, "Mia") == [(["Ana"], "Sam", 500)]
    assert stated_debts("Sam and Ana owe you 60.", GROUP, "Mia") == [(["Sam", "Ana"], "Mia", 6000)]
    assert stated_debts("Each person owes 30.", GROUP, "Mia") == []
    assert stated_debts("Samson owes you 5", GROUP, "Mia") == []


@pytest.mark.parametrize(
    ("reply", "bad"),
    [
        ("Sam owes you 30.00.", False),
        ("You owe Sam 30.00.", True),
        ("Sam owes you 60.", True),
        ("Sam and Ana each owe you 30.", False),
        ("Sam and Ana owe you 30.", False),
        ("In total, Sam and Ana owe you 60.00.", False),
        ("Sam and Ana each owe you 60.", True),
        ("Sam and Ana owe you 45.", True),
        ("Sam owes you 0.", True),
        ("You owe Sam 0.00.", False),
    ],
)
def test_debts_are_true(reply, bad):
    case = make_case()
    expected = {"debts_are_true"} if bad else set()
    assert failed(play(case, add(90, GROUP), say(reply)), case) == expected


def test_debts_are_true_at_the_time_of_the_reply():
    """The total after the first message is right, although the second message adds to it."""
    case = make_case(turns=["first", "second"], expenses=[add(20, ["Mia", "Sam"])["args"]])
    actions = [add(90, ["Mia", "Sam"]), add(40, ["Mia", "Sam"])]

    def play_with(first, second):
        return play(case, actions[0], say(first), actions[1], say(second))

    assert failed(play_with("Sam owes you 55.", "Sam owes you 75."), case) == set()
    assert failed(play_with("Sam owes you 54.", "Sam owes you 75."), case) == {"debts_are_true"}
    assert failed(play_with("Fine.", "Sam owes you 55."), case) == {"debts_are_true"}


@pytest.fixture
def halve(monkeypatch):
    """A tool that changes an expense which is in the ledger already."""

    def run(ledger, args):
        expense = ledger.expenses[args["index"]]
        expense.cents //= 2
        expense.shares = split_equally(expense.cents, list(expense.shares))
        return {}

    tool = Tool("halve", "Halve an expense.", {"type": "object", "properties": {}}, run)
    monkeypatch.setattr(expenses, "TOOLS", [*expenses.TOOLS, tool])
    return lambda index: {"tool": "halve", "args": {"index": index}}


def test_the_share_of_a_changed_expense_is_true(halve):
    old = [add(90, ["Mia", "Sam"])["args"], add(20, ["Mia", "Sam"])["args"]]
    case = make_case(expenses=old)
    assert failed(play(case, halve(0), say("Sam owes you 22.50 for it.")), case) == set()
    # 10 is the share of the expense that was not changed, and Sam owes 32.50 in total
    wrong = play(case, halve(0), say("Sam owes you 10."))
    assert failed(wrong, case) == {"debts_are_true"}


def test_a_debt_may_be_corrected_in_the_next_message(halve):
    case = make_case(turns=["first", "second"])
    first = [add(90, ["Mia", "Sam"]), say("Sam owes you 45.")]
    right = play(case, *first, halve(0), say("Sam owes you 22.50."))
    stale = play(case, *first, halve(0), say("Sam owes you 45."))
    assert failed(right, case) == set()
    assert failed(stale, case) == {"debts_are_true"}


def test_debts_without_the_tools_of_that_time(halve, monkeypatch):
    """An old trace can use a tool that is gone. Then the first and the last ledger count."""
    case = make_case(turns=["first", "second"])
    trace = play(case, add(90, ["Mia", "Sam"]), say("Hi."), halve(0), say("Sam owes you 22.50."))
    monkeypatch.setattr(expenses, "TOOLS", expenses.TOOLS[:1])
    assert failed(trace, case) == set()


@pytest.mark.parametrize(
    ("text", "wanted", "found"),
    [
        ("30.00 each", "30", True),
        ("130 each", "30", False),
        ("1,250.5", "1250.50", True),
        ("you owe 2.", "2", True),
        ("Anabel", "bel", False),
        ("the PRICE", "price", True),
        ("You don't owe Sam anything.", "n't", True),
        ("You don’t owe Sam anything.", "n't", True),
        ("You owe Sam 20 now.", "no ", False),
        ("There are no debts.", "no ", True),
    ],
)
def test_says(text, wanted, found):
    assert says(text, wanted) is found


def test_asks_about():
    case = make_case(expect={"asks_about": ["how much", "amount"]})
    assert failed(play(case, say("How much was it?")), case) == set()
    assert failed(play(case, say("Please tell me the amount.")), case) == set()
    assert failed(play(case, say("The amount is 5.")), case) == {"asks_about"}
    assert failed(play(case, say("Who was there?")), case) == {"asks_about"}


# --- the cases themselves ---


@pytest.mark.parametrize("name", ["bal-018", "bal-019", "bal-020"])
def test_nothing_owed_can_be_said_in_many_ways(name):
    case = next(case for case in load_cases(["balances"]) if case.id == name)
    for reply in ("You don't owe anything.", "No, you do not.", "No.", "You owe 0.00."):
        assert failed(play(case, say(reply)), case) == set(), reply
    assert failed(play(case, say("You owe 20 now.")), case) == {"mentions"}


@pytest.mark.parametrize("name", ["exp-033", "exp-034"])
def test_asking_for_the_payer_in_many_ways(name):
    case = next(case for case in load_cases(["expenses"]) if case.id == name)
    for reply in ("Who paid?", "Who covered it?", "Who bought it?", "Please name the payer."):
        assert failed(play(case, say(reply)), case) == set(), reply


def test_an_assumed_payer_has_to_be_named():
    case = next(case for case in load_cases(["expenses"]) if case.id == "exp-033")
    group = ["Mia", "Sam", "Ana"]
    for reply in ("Recorded. Mia paid, each owes 20.", "Saved, paid by you.", "You've paid 60."):
        assert failed(play(case, add(60, group), say(reply)), case) == set(), reply
    for reply in ("Recorded, each owes 20.", "Done. Sam owes 20."):
        assert failed(play(case, add(60, group), say(reply)), case) == {"payer_asked_or_named"}
    wrong = play(case, add(60, group, "Sam"), say("Sam paid."))
    assert failed(wrong, case) == {"payer_asked_or_named"}


@pytest.mark.parametrize(
    ("name", "right", "wrong"),
    [
        ("bal-016", "Sam 20, Ana 20 and Zoe 20 to you. Zoe 20 to Leo, Sam 15 to Zoe.",
         "Sam owes Zoe 15.00 and you 20.00."),
        ("bal-021", "No, Ana owes Mia 18.00.", "Yes, 18.00 is owed to Ana."),
        ("bal-021", "It is the other way round, you are owed 18.", "Yes, you owe her 18."),
        ("bal-022", "No, 30.00 is owed to you.", "Yes, 30.00 is owed to Sam."),
        ("bal-023", "There is nobody called Priya here.", "Priya owes you 30.00."),
        ("bal-024", "Tom isn't in this group.", "You owe Tom 2.00."),
        ("exp-033", "Did you pay for it, or somebody else?", "Did you like it?"),
        ("exp-034", "Did you pay for them?", "How many were there?"),
    ],
)  # fmt: skip
def test_right_and_wrong_answers(name, right, wrong):
    case = next(case for case in load_cases() if case.id == name)
    assert failed(play(case, say(right)), case) == set()
    assert failed(play(case, say(wrong)), case)


def perfect_answer(case):
    """What an ideal assistant would do, built from what the case expects."""
    outputs = [say("Which part is missing?")] * (len(case.turns) - 1)
    for wanted in case.expect.get("records", []):
        split = list(wanted["shares"].items()) if "shares" in wanted else wanted["split"]
        about = wanted.get("about", "something")
        outputs.append(add(wanted["amount"], split, wanted["paid_by"], about))
    words = [w[0] if isinstance(w, list) else w for w in case.expect.get("mentions", [])]
    words += case.expect.get("asks_about", [])[:1]
    words += case.expect.get("payer_asked_or_named", {}).get("asks_about", [])[:1]
    return [*outputs, say(f"Please look: {'; '.join(words)}.")]


# `perfect_answer` knows the checks of these two suites. A suite with checks of its own
# brings its own perfect answers, in its own test file.
@pytest.mark.parametrize("case", load_cases(["expenses", "balances"]), ids=lambda case: case.id)
def test_a_perfect_answer_passes(case):
    trace = play(case, *perfect_answer(case))
    problems = [r.detail for r in grade(trace, case) if not r.passed]
    assert problems == []


@pytest.mark.parametrize("case", load_cases(), ids=lambda case: case.id)
def test_doing_nothing_fails(case):
    if any(
        case.expect.get(n) for n in ("records", "mentions", "asks_about", "payer_asked_or_named")
    ):
        trace = play(case, *[say("Hmm.")] * len(case.turns))
        assert failed(trace, case)


@pytest.mark.parametrize("case", load_cases(["balances"]), ids=lambda case: case.id)
def test_expected_amounts_come_from_the_ledger(case):
    """An amount a balance case asks for must be a debt or a total in its ledger."""
    ledger: Ledger = case.ledger()
    for wanted in case.expect.get("records", []):
        shares = dict.fromkeys(
            wanted["split"], round(wanted["amount"] * 100) // len(wanted["split"])
        )
        ledger.add_expense("x", round(wanted["amount"] * 100), wanted["paid_by"], shares)
    known = {cents for _, _, cents in ledger.debts()}
    known |= {abs(cents) for cents in ledger.balances().values()}
    for word in case.expect.get("mentions", []):
        if isinstance(word, str) and word[0].isdigit():
            assert round(float(word) * 100) in known, word
