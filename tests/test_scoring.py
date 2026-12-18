from app.services.scoring_service import round_ielts_band


def test_rounds_ielts_average() -> None:
    assert round_ielts_band([6.0, 6.5, 5.5, 6.0]) == 6.0
    assert round_ielts_band([6.5, 6.5, 6.5, 6.5]) == 6.5
    assert round_ielts_band([6.0, 6.0, 6.0, 6.5]) == 6.0


def test_rounds_up_at_quarter_band() -> None:
    assert round_ielts_band([6.0, 6.5, 6.5, 6.5]) == 6.5
    assert round_ielts_band([6.5, 7.0, 7.0, 7.0]) == 7.0
