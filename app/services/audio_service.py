import asyncio
import json
import re
import shutil
from pathlib import Path

from imageio_ffmpeg import get_ffmpeg_exe


SUPPORTED_FORMATS = {".ogg", ".oga", ".mp3", ".wav", ".m4a", ".mp4", ".aac", ".webm"}


class AudioValidationError(ValueError):
    pass


class AudioService:
    def __init__(
        self,
        temp_dir: Path,
        max_size_mb: int = 25,
        max_duration_seconds: int = 300,
        ffmpeg_binary: str | None = None,
        ffprobe_binary: str | None = None,
    ) -> None:
        self.temp_dir = temp_dir
        self.max_size_mb = max_size_mb
        self.max_duration_seconds = max_duration_seconds
        self.ffmpeg_binary = ffmpeg_binary or self._resolve_binary("ffmpeg")
        self.ffprobe_binary = ffprobe_binary or self._resolve_binary("ffprobe")

    @staticmethod
    def _resolve_binary(name: str) -> str:
        resolved = shutil.which(name)
        if resolved:
            return resolved
        winget_link = (
            Path.home()
            / "AppData"
            / "Local"
            / "Microsoft"
            / "WinGet"
            / "Links"
            / f"{name}.exe"
        )
        if winget_link.exists():
            return str(winget_link)
        if name == "ffmpeg":
            return get_ffmpeg_exe()
        return name

    @staticmethod
    def _binary_available(binary: str) -> bool:
        if Path(binary).is_absolute():
            return Path(binary).exists()
        return shutil.which(binary) is not None

    def validate_file(self, path: Path) -> None:
        if path.suffix.lower() not in SUPPORTED_FORMATS:
            raise AudioValidationError(
                f"Unsupported audio format. Supported formats: {', '.join(sorted(SUPPORTED_FORMATS))}"
            )

        size_mb = path.stat().st_size / (1024 * 1024)
        if size_mb > self.max_size_mb:
            raise AudioValidationError(
                f"Audio is too large. Maximum size is {self.max_size_mb} MB."
            )
        if path.stat().st_size <= 0:
            raise AudioValidationError("The uploaded audio is empty.")

    async def probe_duration(self, path: Path) -> float:
        if not self._binary_available(self.ffprobe_binary):
            return await self._probe_duration_with_ffmpeg(path)

        process = await asyncio.create_subprocess_exec(
            self.ffprobe_binary,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await process.communicate()
        if process.returncode != 0:
            raise AudioValidationError(
                f"Could not read audio metadata: {stderr.decode(errors='replace').strip()}"
            )
        try:
            duration = float(json.loads(stdout)["format"]["duration"])
        except (KeyError, ValueError, TypeError, json.JSONDecodeError) as error:
            raise AudioValidationError("Could not determine audio duration.") from error
        return self._validate_duration(duration)

    async def _probe_duration_with_ffmpeg(self, path: Path) -> float:
        process = await asyncio.create_subprocess_exec(
            self.ffmpeg_binary,
            "-hide_banner",
            "-i",
            str(path),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await process.communicate()
        output = stderr.decode(errors="replace")
        match = re.search(
            r"Duration:\s*(\d+):([0-5]\d):([0-5]\d(?:\.\d+)?)",
            output,
        )
        if match is None:
            raise AudioValidationError(
                f"Could not read audio metadata: {output.strip()}"
            )
        hours, minutes, seconds = match.groups()
        duration = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
        return self._validate_duration(duration)

    def _validate_duration(self, duration: float) -> float:
        if duration <= 0:
            raise AudioValidationError("The uploaded audio is empty.")
        if duration > self.max_duration_seconds:
            raise AudioValidationError(
                f"Audio is too long. Maximum duration is {self.max_duration_seconds} seconds."
            )
        return duration

    async def convert_to_wav(self, source: Path) -> Path:
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        target = source.with_suffix(".converted.wav")
        process = await asyncio.create_subprocess_exec(
            self.ffmpeg_binary,
            "-y",
            "-i",
            str(source),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            str(target),
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr = await process.communicate()
        if (
            process.returncode != 0
            or not target.exists()
            or target.stat().st_size <= 0
        ):
            raise AudioValidationError(
                f"Could not process audio: {stderr.decode(errors='replace').strip()}"
            )
        return target

    def cleanup(self, *paths: Path | None) -> None:
        for path in paths:
            if path is None:
                continue
            try:
                path.unlink(missing_ok=True)
            except OSError:
                continue

