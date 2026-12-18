from pathlib import Path

import pytest

from app.services.transcription_service import TranscriptionService, TranscriptionError


def test_rejects_empty_audio(tmp_path: Path) -> None:
    path = tmp_path / "empty.wav"
    path.touch()

    with pytest.raises(TranscriptionError, match="empty"):
        import asyncio

        asyncio.run(TranscriptionService("test-key").transcribe(path))


@pytest.mark.asyncio
async def test_transcribes_audio(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "recording.wav"
    path.write_bytes(b"fake audio")
    service = TranscriptionService("test-key")

    class FakeTranscriptions:
        async def create(self, **kwargs: object) -> str:
            assert kwargs["model"] == "whisper-1"
            assert kwargs["response_format"] == "text"
            return "This is a test transcription."

    class FakeAudio:
        transcriptions = FakeTranscriptions()

    class FakeClient:
        audio = FakeAudio()

    monkeypatch.setattr(service, "client", FakeClient())

    assert await service.transcribe(path) == "This is a test transcription."
