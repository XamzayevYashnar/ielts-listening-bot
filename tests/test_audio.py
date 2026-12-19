from pathlib import Path

import pytest

import app.services.audio_service as audio_service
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


@pytest.mark.asyncio
async def test_convert_rejects_empty_wav_output(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "recording.ogg"
    source.write_bytes(b"audio")
    target = source.with_suffix(".converted.wav")
    target.touch()

    class FakeProcess:
        returncode = 0

        async def communicate(self) -> tuple[bytes, bytes]:
            return b"", b""

    async def fake_create_subprocess_exec(*args: object, **kwargs: object) -> FakeProcess:
        _ = args, kwargs
        return FakeProcess()

    monkeypatch.setattr(
        audio_service.asyncio,
        "create_subprocess_exec",
        fake_create_subprocess_exec,
    )
    service = AudioService(
        tmp_path,
        ffmpeg_binary="ffmpeg",
    )

    with pytest.raises(AudioValidationError, match="Could not process audio"):
        await service.convert_to_wav(source)


def test_resolves_bundled_ffmpeg_when_system_binary_is_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def missing_binary(name: str) -> None:
        _ = name
        return None

    monkeypatch.setattr(audio_service.shutil, "which", missing_binary)
    monkeypatch.setattr(
        audio_service,
        "get_ffmpeg_exe",
        lambda: str(tmp_path / "bundled-ffmpeg.exe"),
    )

    service = AudioService(tmp_path)

    assert service.ffmpeg_binary == str(tmp_path / "bundled-ffmpeg.exe")


@pytest.mark.asyncio
async def test_probe_duration_falls_back_to_ffmpeg(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeProcess:
        returncode = 1

        async def communicate(self) -> tuple[bytes, bytes]:
            return (
                b"",
                b"Duration: 00:01:02.50, start: 0.000000",
            )

    async def fake_create_subprocess_exec(*args: object, **kwargs: object) -> FakeProcess:
        _ = kwargs
        assert args[0] == "bundled-ffmpeg"
        assert args[1:5] == ("-hide_banner", "-i", str(tmp_path / "recording.ogg"))
        return FakeProcess()

    monkeypatch.setattr(
        audio_service.asyncio,
        "create_subprocess_exec",
        fake_create_subprocess_exec,
    )
    service = AudioService(
        tmp_path,
        ffmpeg_binary="bundled-ffmpeg",
        ffprobe_binary="missing-ffprobe",
    )

    assert await service.probe_duration(tmp_path / "recording.ogg") == 62.5
