from pathlib import Path

import pytest

from app.services.audio_service import AudioService, AudioValidationError


def test_rejects_unsupported_format(tmp_path: Path) -> None:
    path = tmp_path / "recording.txt"
    path.write_text("not audio")

    with pytest.raises(AudioValidationError, match="Unsupported"):
        AudioService(tmp_path).validate_file(path)


def test_rejects_empty_audio(tmp_path: Path) -> None:
    path = tmp_path / "recording.wav"
    path.touch()

    with pytest.raises(AudioValidationError, match="empty"):
        AudioService(tmp_path).validate_file(path)


def test_accepts_supported_audio_within_size(tmp_path: Path) -> None:
    path = tmp_path / "recording.mp3"
    path.write_bytes(b"audio")

    AudioService(tmp_path).validate_file(path)
