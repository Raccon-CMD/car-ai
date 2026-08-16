import base64
import mimetypes
import os
import time
from typing import List, Optional, Tuple

import requests

from config.logger import setup_logging
from core.providers.asr.base import ASRProviderBase
from core.providers.asr.dto.dto import InterfaceType
from core.utils.util import check_model_key

TAG = __name__
logger = setup_logging()


class ASRProvider(ASRProviderBase):
    def __init__(self, config: dict, delete_audio_file: bool):
        super().__init__()
        self.interface_type = InterfaceType.NON_STREAM
        self.api_key = config.get("api_key")
        self.api_url = self._normalize_api_url(
            config.get(
                "api_url",
                config.get("base_url", "https://api.xiaomimimo.com/v1/chat/completions"),
            )
        )
        self.model = config.get("model_name", "mimo-v2.5-asr")
        self.language = config.get("language", "auto")
        self.timeout = int(config.get("timeout", 60))
        self.output_dir = config.get("output_dir", "tmp/")
        self.delete_audio_file = delete_audio_file

        os.makedirs(self.output_dir, exist_ok=True)
        model_key_msg = check_model_key("ASR", self.api_key)
        if model_key_msg:
            logger.bind(tag=TAG).error(model_key_msg)

    def _normalize_api_url(self, api_url: str) -> str:
        api_url = (api_url or "").rstrip("/")
        if api_url.endswith("/chat/completions"):
            return api_url
        return f"{api_url}/chat/completions"

    def requires_file(self) -> bool:
        return True

    def prefers_temp_file(self) -> bool:
        return True

    async def speech_to_text(
        self,
        opus_data: List[bytes],
        session_id: str,
        audio_format="opus",
        artifacts=None,
    ) -> Tuple[Optional[str], Optional[str]]:
        file_path = None
        saved_file_path = None
        try:
            if artifacts is None:
                return "", None

            file_path = artifacts.temp_path or artifacts.file_path
            saved_file_path = artifacts.file_path
            if not file_path:
                return "", saved_file_path

            with open(file_path, "rb") as audio_file:
                audio_base64 = base64.b64encode(audio_file.read()).decode("utf-8")

            mime_type = self._guess_supported_mime_type(file_path)
            payload = {
                "model": self.model,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "input_audio",
                                "input_audio": {
                                    "data": f"data:{mime_type};base64,{audio_base64}"
                                },
                            }
                        ],
                    }
                ],
                "asr_options": {
                    "language": self.language,
                },
            }
            headers = {
                "api-key": self.api_key,
                "Content-Type": "application/json",
            }

            start_time = time.time()
            response = requests.post(
                self.api_url,
                json=payload,
                headers=headers,
                timeout=self.timeout,
            )
            logger.bind(tag=TAG).debug(
                f"Xiaomi MiMo ASR elapsed: {time.time() - start_time:.3f}s | "
                f"status: {response.status_code} | result: {response.text}"
            )

            if response.status_code != 200:
                raise Exception(
                    f"Xiaomi MiMo ASR request failed: "
                    f"{response.status_code} - {response.text}"
                )

            text = self._extract_text(response.json())
            return text, saved_file_path
        except Exception as e:
            logger.bind(tag=TAG).error(f"Xiaomi MiMo ASR failed: {e}")
            return "", saved_file_path

    def _extract_text(self, response_data: dict) -> str:
        choices = response_data.get("choices") or []
        if not choices:
            return ""

        message = choices[0].get("message") or {}
        content = message.get("content", "")
        if isinstance(content, str):
            return content.strip()

        if isinstance(content, list):
            text_parts = []
            for item in content:
                if not isinstance(item, dict):
                    continue
                text = item.get("text")
                if text:
                    text_parts.append(text)
            return "".join(text_parts).strip()

        return ""

    def _guess_supported_mime_type(self, file_path: str) -> str:
        extension = os.path.splitext(file_path)[1].lower()
        if extension == ".wav":
            return "audio/wav"
        if extension == ".mp3":
            return "audio/mpeg"
        return mimetypes.guess_type(file_path)[0] or "audio/wav"
