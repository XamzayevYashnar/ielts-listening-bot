from math import floor


def round_ielts_band(values: list[float]) -> float:
    if not values:
        raise ValueError("At least one IELTS criterion score is required")
    if any(score < 0 or score > 9 for score in values):
        raise ValueError("IELTS criterion scores must be between 0 and 9")

    average = sum(values) / len(values)
    # IELTS reports bands in whole or 0.5 increments. Averages ending in .25
    # round up to the next 0.5; averages ending in .75 round up to the next whole.
    rounded = floor((average + 0.25) / 0.5) * 0.5
    return min(9.0, max(0.0, rounded))

