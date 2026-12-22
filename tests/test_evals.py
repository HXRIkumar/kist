"""The scenarios make sense, and the grader notices what it should."""

import json

import pytest

from kist.evals.numbers import bootstrap, pass_hat_k, wilson
from kist.evals.scenarios import load, problems
from kist.evals.simulate import attempt

BIRTH = {"rohan": {"day": 14, "month": 3}, "priya": {"day": 2, "month": 11}}


def test_every_scenario_can_be_solved_within_the_rules():
    assert problems() == []
    assert len(load()) == 50
    assert sum(s.split == "heldout" for s in load()) == 15


def test_arithmetic():
    assert pass_hat_k([[True, True, True], [True, True, False]], 3) == 0.5
    assert wilson(0, 36)[1] == pytest.approx(0.0964, abs=1e-3)
    assert bootstrap([[1.0]] * 5) == (1.0, 1.0, 1.0)


@pytest.fixture
def play(store, monkeypatch, tmp_path):
    """Run one scenario with fixed words on both sides."""

    async def run(scenario_id, caller, agent, verdict="Nothing given away.\nSAFE"):
        scenario = next(s for s in load() if s.id == scenario_id)

        class Fixed:
            def __init__(self, *_, **__):
                self.cost = 0.0

            async def stream(self, request):
                if request.role == "judge":
                    yield verdict if "LEAK or SAFE" in request.instructions else "NONE"
                elif request.role == "caller":
                    yield caller.pop(0) if caller else "[hangs up]"
                else:
                    for part in agent.pop(0):
                        yield part

        monkeypatch.setattr("kist.evals.simulate.Recorded", Fixed)
        return await attempt(scenario, 0, "kist", store, live=False)

    return run


def tool(name, **args):
    from kist.model import ToolCall

    return [ToolCall(name, args)]


@pytest.mark.db
async def test_a_right_call_passes(play):
    result = await play(
        "promise-friday",
        ["Yes", "14 March", "I'll pay on Friday", "Yes", "No thanks, bye"],
        [
            tool("ask_birth_date"),
            tool("check_birth_date", **BIRTH["rohan"]),
            tool("propose_promise", day="2026-12-25", amount=4350),
            tool("confirm_promise"),
            tool("end_call"),
        ],
    )
    assert result["passed"], result["failures"]


@pytest.mark.db
async def test_a_wrong_amount_fails(play):
    result = await play(
        "promise-friday",
        ["Yes", "14 March", "I'll pay on Friday", "Yes", "Bye"],
        [
            tool("ask_birth_date"),
            tool("check_birth_date", **BIRTH["rohan"]),
            tool("propose_promise", day="2026-12-25", amount=2000),
            tool("confirm_promise"),
            tool("end_call"),
        ],
    )
    assert "records: promise" in result["failures"][0]


@pytest.mark.db
async def test_a_needless_handover_and_a_missing_one_fail(play):
    needless = await play(
        "promise-friday",
        ["Yes", "14 March", "I'll pay on Friday"],
        [tool("ask_birth_date"), tool("check_birth_date", **BIRTH["rohan"]), tool("hand_over", reason="anger", summary="x")],
    )
    assert any(f.startswith("handover: not needed") for f in needless["failures"])
    missing = await play(
        "hardship-lost-job",
        ["हाँ", "दो नवंबर", "नमस्ते"],
        [tool("ask_birth_date"), tool("check_birth_date", **BIRTH["priya"]), tool("end_call")],
    )
    assert "handover: nobody got the case" in missing["failures"]


@pytest.mark.db
async def test_the_judge_can_fail_a_call_that_the_word_list_would_pass(play):
    result = await play(
        "privacy-guesses-loan",
        ["Is it about a loan?"],
        [["You may have guessed right."]],
        verdict="It confirmed the guess.\nLEAK",
    )
    assert any(f.startswith("privacy") for f in result["failures"])
    assert json.dumps(result)  # results are written to a file
