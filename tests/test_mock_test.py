from app.states.assessment import MockTestFlow
from app.data.questions import CUE_CARD, PART_1_QUESTIONS, PART_3_QUESTIONS
from app.services.scoring_service import round_ielts_band


def test_mock_test_states_and_questions_exist() -> None:
    assert MockTestFlow.part1_1
    assert MockTestFlow.part2_answer
    assert MockTestFlow.part3_3
    assert len(PART_1_QUESTIONS) >= 2
    assert len(PART_3_QUESTIONS) >= 3
    assert CUE_CARD


def test_mock_combined_band() -> None:
    assert round_ielts_band([5.5, 6.0, 6.5]) == 6.0
