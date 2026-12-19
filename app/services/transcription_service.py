from pathlib import Path
from openai import AsyncOpenAI, AuthenticationError


class TranscriptionError(RuntimeError):
    pass

class TranscriptionService:
    def __init__(self, api_key: str, model: str = "whisper-1") -> None:
        self.model = model
        self.client = AsyncOpenAI(api_key=api_key)

    async def transcribe(self, audio_path: Path) -> str:
        if not audio_path.is_file() or audio_path.stat().st_size == 0:
            raise TranscriptionError("The audio file is empty.")

        try:
            with audio_path.open("rb") as audio_file:
                response = await self.client.audio.transcriptions.create(
                    model=self.model,
                    file=(audio_path.name, audio_file, "audio/wav"),
                    response_format="text",
                )
        except AuthenticationError as error:
            raise TranscriptionError(
                "Speech recognition is unavailable because the OpenAI API key is invalid or unauthorized."
            ) from error
        except Exception as error:
            raise TranscriptionError("Speech recognition failed.") from error

        text = str(response).strip() if not isinstance(response, str) else response.strip()
        if not text:
            raise TranscriptionError("Speech recognition returned no transcription.")
        return text

