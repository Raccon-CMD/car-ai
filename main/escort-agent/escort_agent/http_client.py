from typing import Any, Dict, Optional
from urllib.parse import urljoin

import httpx


class ApiNotConfigured(RuntimeError):
    pass


class ApiRequestError(RuntimeError):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message

    def to_result(self) -> Dict[str, Any]:
        return {"code": self.status_code, "msg": self.message, "data": None}


class HttpClient:
    def __init__(
        self,
        base_url: str,
        token: str = "",
        timeout: float = 8,
        auth_scheme: str = "bearer",
        service_name: str = "外部接口",
        auth_header: str = "Authorization",
    ):
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout
        self.auth_scheme = auth_scheme.lower()
        self.service_name = service_name
        self.auth_header = auth_header.strip() or "Authorization"

    def _url(self, path: str) -> str:
        if not self.base_url:
            raise ApiNotConfigured("base_url missing")
        return urljoin(self.base_url + "/", path.lstrip("/"))

    def _headers(self, *, include_content_type: bool = True) -> Dict[str, str]:
        headers = {"Content-Type": "application/json"} if include_content_type else {}
        if self.token:
            headers[self.auth_header] = self.token if self.auth_scheme == "raw" else f"Bearer {self.token}"
        return headers

    async def get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get(
                self._url(path),
                params=_clean(params),
                headers=self._headers(include_content_type=False),
            )
            _raise_for_status(response, self.service_name)
            return _json(response)

    async def post(self, path: str, body: Dict[str, Any]) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post(self._url(path), json=body, headers=self._headers())
            _raise_for_status(response, self.service_name)
            return _json(response)


    async def put(self, path: str, body: Dict[str, Any]) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.put(self._url(path), json=body, headers=self._headers())
            _raise_for_status(response, self.service_name)
            return _json(response)


def _clean(params: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    return {k: v for k, v in (params or {}).items() if v not in (None, "")}


def _json(response: httpx.Response) -> Dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        return {"code": response.status_code, "msg": response.text, "data": None}
    return data if isinstance(data, dict) else {"code": response.status_code, "data": data}


def _raise_for_status(response: httpx.Response, service_name: str = "外部接口") -> None:
    if response.status_code < 400:
        return
    if response.status_code in (401, 403):
        message = f"{service_name}鉴权失败，请检查对应 API Token 配置。"
    else:
        message = f"{service_name}请求失败，HTTP {response.status_code}。"
    raise ApiRequestError(response.status_code, message)


def api_ok(result: Dict[str, Any]) -> bool:
    if "code" not in result:
        return True
    return result.get("code") in (0, 200, "0", "200")
