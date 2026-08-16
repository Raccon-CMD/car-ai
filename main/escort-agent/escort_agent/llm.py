import json
from typing import Any, AsyncIterator, Dict, Iterable, List, Optional

import httpx

from .settings import Settings


class LLMChatClient:
    def __init__(self, settings: Settings):
        self.api_url = self._normalize_api_url(settings.llm_api_url)
        self.api_key = settings.llm_api_key
        self.model = settings.llm_model
        self.temperature = settings.llm_temperature
        self.max_tokens = settings.llm_max_tokens
        self.system_prompt = settings.llm_system_prompt
        self.timeout = settings.llm_timeout_seconds
        self.thinking_type = settings.llm_thinking_type

    @property
    def configured(self) -> bool:
        return bool(self.api_url and self.api_key and self.model)

    async def complete_with_tools(
        self,
        messages: Iterable[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        tool_choice: str = "auto",
    ) -> Dict[str, Any]:
        """OpenAI-compatible tool calling. Returns {content, tool_calls, finish_reason}."""
        if not self.configured:
            return {
                "content": "押运Agent模型未配置，请先配置 LLM API Key。",
                "tool_calls": [],
                "finish_reason": "stop",
            }

        payload = self._payload_with_tools(messages, tools, tool_choice)
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await client.post(self.api_url, json=payload, headers=self._headers())
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                return {
                    "content": self._http_error_message(exc),
                    "tool_calls": [],
                    "finish_reason": "error",
                }
            except httpx.RequestError as exc:
                return {
                    "content": self._request_error_message(exc),
                    "tool_calls": [],
                    "finish_reason": "error",
                }
            data = response.json()
            return {
                "content": self._extract_content(data),
                "tool_calls": self._extract_tool_calls(data),
                "finish_reason": self._extract_finish_reason(data),
            }

    async def complete(self, messages: Iterable[Dict[str, Any]], user_text: str = "") -> str:
        if not self.configured:
            return "押运Agent模型未配置，请先配置 LLM API Key。"

        payload = self._payload(messages, user_text)
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            try:
                response = await client.post(self.api_url, json=payload, headers=self._headers())
                response.raise_for_status()
            except httpx.HTTPStatusError as exc:
                return self._http_error_message(exc)
            except httpx.RequestError as exc:
                return self._request_error_message(exc)
            return self._extract_content(response.json()) or "模型没有返回内容。"

    async def stream(self, messages: Iterable[Dict[str, Any]], user_text: str = "") -> AsyncIterator[str]:
        if not self.configured:
            yield "押运Agent模型未配置，请先配置 LLM API Key。"
            return

        payload = self._payload(messages, user_text, stream=True)
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                async with client.stream("POST", self.api_url, json=payload, headers=self._headers()) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        piece = self._parse_stream_line(line)
                        if piece:
                            yield piece
        except httpx.HTTPStatusError as exc:
            yield self._http_error_message(exc)
        except httpx.RequestError as exc:
            yield self._request_error_message(exc)

    def _headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def _payload(self, messages: Iterable[Dict[str, Any]], user_text: str, stream: bool = False) -> Dict[str, Any]:
        payload = {
            "model": self.model,
            "messages": self._messages(messages, user_text),
            "temperature": self.temperature,
            "max_completion_tokens": self.max_tokens,
        }
        if stream:
            payload["stream"] = True
        return payload

    def _messages(self, messages: Iterable[Dict[str, Any]], user_text: str) -> List[Dict[str, str]]:
        cleaned = [{"role": "system", "content": self.system_prompt}]
        for message in messages or []:
            role = message.get("role")
            if role not in {"user", "assistant"}:
                continue
            content = message.get("content") or ""
            if isinstance(content, str) and content.strip():
                cleaned.append({"role": role, "content": content})
        if len(cleaned) == 1 and user_text:
            cleaned.append({"role": "user", "content": user_text})
        return cleaned

    def _extract_content(self, data: Dict[str, Any]) -> str:
        choices = data.get("choices") or []
        if not choices:
            return ""
        message = choices[0].get("message") or {}
        content = message.get("content") or ""
        if isinstance(content, str):
            return content.strip()
        if isinstance(content, list):
            parts = []
            for item in content:
                if isinstance(item, dict) and item.get("text"):
                    parts.append(str(item["text"]))
            return "".join(parts).strip()
        return str(content).strip()

    def _parse_stream_line(self, line: str) -> Optional[str]:
        line = (line or "").strip()
        if not line:
            return None
        if line.startswith("data:"):
            line = line[5:].strip()
        if line == "[DONE]":
            return None
        try:
            data = json.loads(line)
        except json.JSONDecodeError:
            return None
        choices = data.get("choices") or []
        if not choices:
            return None
        delta = choices[0].get("delta") or {}
        content = delta.get("content")
        return content if isinstance(content, str) else None

    def _payload_with_tools(
        self,
        messages: Iterable[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        tool_choice: str = "auto",
    ) -> Dict[str, Any]:
        """Build payload with tool definitions for tool-calling requests."""
        payload = {
            "model": self.model,
            "messages": self._messages_for_tools(messages),
            "temperature": self.temperature,
            "max_completion_tokens": self.max_tokens,
            "tools": tools,
            "tool_choice": tool_choice,
        }
        return payload

    def _messages_for_tools(self, messages: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Build messages list supporting system/user/assistant/tool roles."""
        cleaned: List[Dict[str, Any]] = []
        for message in messages or []:
            role = message.get("role")
            if role not in {"system", "user", "assistant", "tool"}:
                continue
            content = message.get("content")
            if content is not None and not isinstance(content, str):
                content = json.dumps(content)
            if role == "tool":
                cleaned.append({
                    "role": "tool",
                    "tool_call_id": message.get("tool_call_id", ""),
                    "content": content or "",
                })
            elif role == "assistant":
                msg: Dict[str, Any] = {"role": "assistant"}
                if content:
                    msg["content"] = content
                if message.get("tool_calls"):
                    msg["tool_calls"] = message["tool_calls"]
                cleaned.append(msg)
            elif role in ("system", "user"):
                cleaned.append({"role": role, "content": content or ""})
        return cleaned

    def _extract_tool_calls(self, data: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Extract tool_calls array from LLM response."""
        choices = data.get("choices") or []
        if not choices:
            return []
        message = choices[0].get("message") or {}
        tool_calls = message.get("tool_calls") or []
        result = []
        for tc in tool_calls:
            if not isinstance(tc, dict):
                continue
            parsed: Dict[str, Any] = {
                "id": tc.get("id", ""),
                "type": tc.get("type", "function"),
            }
            func = tc.get("function")
            if isinstance(func, dict):
                parsed["function"] = {
                    "name": func.get("name", ""),
                    "arguments": func.get("arguments", "{}"),
                }
            result.append(parsed)
        return result

    def _extract_finish_reason(self, data: Dict[str, Any]) -> str:
        """Extract finish_reason from LLM response."""
        choices = data.get("choices") or []
        if not choices:
            return ""
        return choices[0].get("finish_reason", "") or ""

    def _normalize_api_url(self, api_url: str) -> str:
        api_url = (api_url or "").rstrip("/")
        if api_url.endswith("/chat/completions"):
            return api_url
        return f"{api_url}/chat/completions"

    def _http_error_message(self, exc: httpx.HTTPStatusError) -> str:
        status_code = exc.response.status_code
        try:
            detail = exc.response.text[:160] if exc.response is not None else ""
        except Exception:
            detail = ""
        if status_code == 401:
            return "押运Agent模型鉴权失败，请检查 LLM API Key。"
        if status_code == 404:
            return "押运Agent模型地址或模型名不可用，请检查 LLM Base URL 和模型配置。"
        if detail:
            return f"押运Agent模型请求失败，状态码{status_code}：{detail}"
        return f"押运Agent模型请求失败，状态码{status_code}。"

    def _request_error_message(self, exc: httpx.RequestError) -> str:
        if isinstance(exc, httpx.TimeoutException):
            return "押运Agent模型请求超时，请稍后重试。"
        detail = str(exc)[:160]
        if detail:
            return f"押运Agent模型请求失败：{detail}"
        return "押运Agent模型请求失败，请检查网络和模型服务配置。"
