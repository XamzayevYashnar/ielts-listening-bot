from aiogram.fsm.state import State, StatesGroup


class AssessmentFlow(StatesGroup):
    waiting_for_answer = State()


class QuickCheckFlow(StatesGroup):
    waiting_for_answer = State()


class MockTestFlow(StatesGroup):
    part1_1 = State()
    part1_2 = State()
    part2_preparation = State()
    part2_answer = State()
    part3_1 = State()
    part3_2 = State()
    part3_3 = State()


class FeatureFlow(StatesGroup):
    fix_mistakes = State()
    feedback = State()



