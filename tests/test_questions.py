from helpers import make_case, play, say

from evals.judge import Judge, applicable
from tally.models import ScriptedModel


def test_questions_only_and_structured_response():
    case = make_case(turns=["I covered the ferry."])
    question = play(case, say("How much was the ticket?"))
    statement = play(case, say("Done."))
    assert applicable("questions", question)
    assert not applicable("questions", statement)
    assert applicable("v2", statement)
    assert applicable("questions", play(case, say("Please tell me the price.")))
    model = ScriptedModel([dict(missing="amount", critique="Asks for the price.", verdict="pass")])
    assert Judge(model, "questions").judge(question)["passed"] is True


def test_separate_question_reviews(monkeypatch):
    from types import SimpleNamespace

    from evals.commands import review

    case = make_case()
    t = play(case, say("Which one?"))
    monkeypatch.setattr(
        review, "load_run", lambda name: SimpleNamespace(name=name, traces=[t], results=[])
    )
    args = SimpleNamespace(
        run_name="demo", live=False, sample=None, person="reviewer", questions=True
    )
    assert review.load_review(args).person == "reviewer-questions"
    args.questions = False
    assert review.load_review(args).person == "reviewer"
