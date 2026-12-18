from pathlib import Path

import pytest

from app.bot.setup import create_dispatcher
from app.services.audio_service import AudioService, AudioValidationError
from app.services.scoring_service import round_ielts_band


def test_dispatcher_includes_main_and_audio_routers() -> None:
    dispatcher, _ = create_dispatcher(openai_api_key="test-key")

    assert len(dispatcher.sub_routers) == 2


def test_supported_audio_validation_rejects_too_large_file(tmp_path: Path) -> None:
    path = tmp_path / "large.wav"
    path.write_bytes(b"x" * 1025)
    service = AudioService(tmp_path, max_size_mb=0)

    with pytest.raises(AudioValidationError, match="too large"):
        service.validate_file(path)


def test_scoring_is_deterministic_across_repeated_calls() -> None:
    criteria = [6.0, 6.5, 5.5, 6.0]

    assert round_ielts_band(criteria) == round_ielts_band(criteria)
