import audioop
import base64
import json
import os
import uuid
from datetime import datetime

import requests

from config.logger import setup_logging
from core.providers.tts.base import TTSProviderBase
from core.providers.tts.dto.dto import SentenceType
from core.utils.tts import MarkdownCleaner
from core.utils.util import check_model_key

TAG = __name__
logger = setup_logging()


class TTSProvider(TTSProviderBase):
    def __init__(self, config, delete_audio_file):
        super().__init__(config, delete_audio_file)
        self.api_key = config.get("api_key")
        self.api_url = self._normalize_api_url(
            config.get("api_url", "https://api.xiaomimimo.com/v1/chat/completions")
        )
        self.model = config.get("model", "mimo-v2.5-tts")
        self.voice = config.get("voice", "Chloe")
        self.style = config.get("style", "")
        self.audio_file_type = config.get("format", "wav")
        self.stream = str(config.get("stream", "false")).lower() == "true"
        self.stream_format = config.get("stream_format", "pcm16")
        self.source_sample_rate = int(
            config.get("sample_rate") or config.get("source_sample_rate") or 24000
        )
        self.timeout = int(config.get("timeout", 60))
        self.output_file = config.get("output_dir", "tmp/")
        self._pcm_buffer = bytearray()
        self._resample_state = None

        model_key_msg = check_model_key("TTS", self.api_key)
        if model_key_msg:
            logger.bind(tag=TAG).error(model_key_msg)

    def _normalize_api_url(self, api_url):
        api_url = (api_url or "").rstrip("/")
        if api_url.endswith("/chat/completions"):
            return api_url
        return f"{api_url}/chat/completions"

    def generate_filename(self, extension=None):
        if extension is None:
            extension = f".{self.audio_file_type}"
        if not extension.startswith("."):
            extension = f".{extension}"
        return os.path.join(
            self.output_file,
            f"tts-{datetime.now().date()}@{uuid.uuid4().hex}{extension}",
        )

    def _build_messages(self, text):
        messages = []
        if self.style:
            messages.append({"role": "user", "content": self.style})
        messages.append({"role": "assistant", "content": text})
        return messages

    def to_tts_stream(self, text, opus_handler=None) -> None:
        if not self.stream:
            return super().to_tts_stream(text, opus_handler=opus_handler)

        original_text = text
        text = MarkdownCleaner.clean_markdown(text)
        if self._correct_words_pattern:
            text = self._correct_words_pattern.sub(
                lambda m: self.correct_words[m.group(0)], text
            )
        if not text:
            return None

        opus_handler = opus_handler or self.handle_opus
        sentence_id = getattr(self, "current_sentence_id", None)
        self.tts_audio_queue.put((SentenceType.FIRST, None, original_text, sentence_id))

        frames_sent = 0

        def handle_stream_opus(opus_data):
            nonlocal frames_sent
            frames_sent += 1
            opus_handler(opus_data)

        max_repeat_time = 5
        while max_repeat_time > 0:
            try:
                self._pcm_buffer.clear()
                self._resample_state = None
                audio_chunk_count = self._run_streaming_tts(text, handle_stream_opus)
                if audio_chunk_count == 0:
                    raise ValueError("Xiaomi MiMo TTS stream returned no audio data")
                logger.bind(tag=TAG).info(
                    f"语音生成成功: {original_text}，重试{5 - max_repeat_time}次"
                )
                return None
            except Exception as e:
                logger.bind(tag=TAG).warning(
                    f"语音生成失败{5 - max_repeat_time + 1}次: {original_text}，错误: {e}"
                )
                if frames_sent > 0:
                    logger.bind(tag=TAG).warning(
                        "小米流式TTS已发送部分音频，停止重试以避免重复播放"
                    )
                    break
                max_repeat_time -= 1

        logger.bind(tag=TAG).error(
            f"语音生成失败: {original_text}，请检查网络或服务是否正常"
        )
        return None

    def _run_streaming_tts(self, text, opus_handler):
        headers = {
            "api-key": self.api_key,
            "Content-Type": "application/json",
        }
        data = {
            "model": self.model,
            "messages": self._build_messages(text),
            "audio": {
                "voice": self.voice,
                "format": self.stream_format,
            },
            "stream": True,
        }

        audio_chunk_count = 0
        with requests.post(
            self.api_url,
            json=data,
            headers=headers,
            stream=True,
            timeout=self.timeout,
        ) as response:
            if response.status_code != 200:
                raise Exception(
                    f"Xiaomi MiMo TTS stream request failed: "
                    f"{response.status_code} - {response.text}"
                )

            for raw_line in response.iter_lines(decode_unicode=True):
                if not raw_line:
                    continue
                line = raw_line.strip()
                if line.startswith("data:"):
                    line = line[5:].strip()
                if line == "[DONE]":
                    break

                audio_bytes = self._extract_stream_audio_bytes(line)
                if not audio_bytes:
                    continue

                audio_chunk_count += 1
                self._push_pcm_audio(audio_bytes, opus_handler, end_of_stream=False)

        self._push_pcm_audio(b"", opus_handler, end_of_stream=True)
        return audio_chunk_count

    def _extract_stream_audio_bytes(self, line):
        try:
            response_data = json.loads(line)
        except json.JSONDecodeError:
            logger.bind(tag=TAG).warning(f"小米TTS流式响应JSON解析失败: {line[:120]}")
            return None

        for choice in response_data.get("choices") or []:
            delta = choice.get("delta") or {}
            audio = delta.get("audio") or {}
            audio_data = audio.get("data")
            if audio_data:
                if "," in audio_data and audio_data.startswith("data:"):
                    audio_data = audio_data.split(",", 1)[1]
                return base64.b64decode(audio_data)
        return None

    def _push_pcm_audio(self, pcm_data, opus_handler, end_of_stream=False):
        if pcm_data:
            pcm_data = self._resample_pcm_if_needed(pcm_data)
            self._pcm_buffer.extend(pcm_data)

        if not hasattr(self, "opus_encoder") or self.opus_encoder is None:
            return

        frame_bytes = int(
            self.opus_encoder.sample_rate
            * self.opus_encoder.channels
            * self.opus_encoder.frame_size_ms
            / 1000
            * 2
        )

        while len(self._pcm_buffer) >= frame_bytes:
            frame = bytes(self._pcm_buffer[:frame_bytes])
            del self._pcm_buffer[:frame_bytes]
            self.opus_encoder.encode_pcm_to_opus_stream(
                frame, end_of_stream=False, callback=opus_handler
            )

        if end_of_stream:
            if self._pcm_buffer:
                self.opus_encoder.encode_pcm_to_opus_stream(
                    bytes(self._pcm_buffer),
                    end_of_stream=True,
                    callback=opus_handler,
                )
                self._pcm_buffer.clear()
            else:
                self.opus_encoder.encode_pcm_to_opus_stream(
                    b"", end_of_stream=True, callback=opus_handler
                )
            self._resample_state = None

    def _resample_pcm_if_needed(self, pcm_data):
        if not hasattr(self, "opus_encoder") or self.opus_encoder is None:
            return pcm_data

        target_sample_rate = self.opus_encoder.sample_rate
        if self.source_sample_rate == target_sample_rate:
            return pcm_data

        converted, self._resample_state = audioop.ratecv(
            pcm_data,
            2,
            1,
            self.source_sample_rate,
            target_sample_rate,
            self._resample_state,
        )
        return converted

    async def text_to_speak(self, text, output_file):
        headers = {
            "api-key": self.api_key,
            "Content-Type": "application/json",
        }

        data = {
            "model": self.model,
            "messages": self._build_messages(text),
            "audio": {
                "voice": self.voice,
                "format": self.audio_file_type,
            },
        }

        response = requests.post(
            self.api_url,
            json=data,
            headers=headers,
            timeout=self.timeout,
        )
        if response.status_code != 200:
            raise Exception(
                f"Xiaomi MiMo TTS request failed: "
                f"{response.status_code} - {response.text}"
            )

        audio_bytes = self._extract_audio_bytes(response.json())
        if output_file:
            with open(output_file, "wb") as audio_file:
                audio_file.write(audio_bytes)
        else:
            return audio_bytes

    def _extract_audio_bytes(self, response_data):
        choices = response_data.get("choices") or []
        if not choices:
            raise ValueError("Xiaomi MiMo TTS response has no choices")

        message = choices[0].get("message") or {}
        audio = message.get("audio") or {}
        audio_data = audio.get("data")

        if not audio_data:
            raise ValueError("Xiaomi MiMo TTS response has no audio data")

        if "," in audio_data and audio_data.startswith("data:"):
            audio_data = audio_data.split(",", 1)[1]

        return base64.b64decode(audio_data)
