"""处置卡查询 HTTP 接口，供 StackChan 等外部设备调用"""

import json
import requests
from aiohttp import web

TAG = __name__


class DisposalCardHandler:
    def __init__(self, config: dict):
        self.config = config
        self.kb_config = config.get("plugins", {}).get("escort_agent", {}).get("knowledge_base", {})

    async def handle_query(self, request):
        """GET /api/disposal_card?un=1090 或 POST JSON {"un": "1090"}"""
        try:
            # 解析参数
            if request.method == "POST":
                body = await request.json()
                un_number = body.get("un", body.get("un_number", ""))
            else:
                un_number = request.query.get("un", request.query.get("un_number", ""))

            if not un_number:
                return web.json_response({"code": 400, "msg": "请提供 un 参数，如 ?un=1090"})

            # 调用处置卡 API
            base_url = self.kb_config.get("base_url", "")
            if not base_url:
                return web.json_response({"code": 500, "msg": "知识库未配置"})

            api_url = f"{base_url}/apis/disposal_card/search/searchdisposalcardinfo"
            params = {
                "unCodes": str(un_number),
                "personCode": self.kb_config.get("person_code", "escort-agent"),
                "rowLength": 3,
                "pageNum": 1,
            }

            headers = {}
            token = self.kb_config.get("api_token", "")
            if token:
                auth_scheme = self.kb_config.get("auth_scheme", "bearer").lower()
                headers["Authorization"] = token if auth_scheme == "raw" else f"Bearer {token}"

            resp = requests.get(api_url, params=params, headers=headers, timeout=10)
            resp.raise_for_status()
            data = resp.json()

            return web.json_response({"code": 200, "data": data})

        except requests.exceptions.RequestException as e:
            return web.json_response({"code": 502, "msg": f"知识库请求失败: {str(e)}"})
        except Exception as e:
            return web.json_response({"code": 500, "msg": f"服务器错误: {str(e)}"})
