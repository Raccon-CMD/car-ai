import asyncio
import json
import uuid

from aiohttp import web

from core.api.base_handler import BaseHandler
from core.providers.tts.dto.dto import ContentType, SentenceType, TTSMessageDTO

TAG = __name__


class AgentSpeakHandler(BaseHandler):
    def __init__(self, config: dict, websocket_server=None):
        super().__init__(config)
        self.websocket_server = websocket_server

    async def handle_options(self, request):
        """处理 OPTIONS 请求（CORS 预检）"""
        response = web.Response(body=b"", content_type="text/plain")
        self._add_cors_headers(response)
        response.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
        return response

    async def handle_post(self, request):
        try:
            if not self._authorized(request):
                response = web.json_response({"code": 401, "msg": "unauthorized"})
                self._add_cors_headers(response)
                return response

            body = await request.json()
            device_id = (body.get("device_id") or "").strip()
            text = (body.get("text") or body.get("content") or "").strip()
            priority = body.get("priority", 5)
            biz_serial_no = body.get("biz_serial_no") or uuid.uuid4().hex
            if not device_id or not text:
                response = web.json_response(
                    {"code": 400, "msg": "device_id and text are required"}
                )
                self._add_cors_headers(response)
                return response
            if self.websocket_server is None:
                response = web.json_response(
                    {"code": 503, "msg": "websocket server is not attached"}
                )
                self._add_cors_headers(response)
                return response

            conn = await self.websocket_server.get_active_connection(device_id)
            if conn is None:
                response = web.json_response(
                    {"code": 404, "msg": "device is offline", "device_id": device_id}
                )
                self._add_cors_headers(response)
                return response
            if conn.tts is None:
                response = web.json_response(
                    {"code": 409, "msg": "device tts is not ready", "device_id": device_id}
                )
                self._add_cors_headers(response)
                return response

            # 复用当前 sentence_id，避免 TTS 被 sentence_id 过滤
            sentence_id = conn.sentence_id or uuid.uuid4().hex
            conn.sentence_id = sentence_id  # 确保 conn.sentence_id 与 message 一致
            conn.client_abort = False

            self.logger.bind(tag=TAG).info(f"Agent speak: device={device_id}, text={text[:50]}, sentence_id={sentence_id}")

            # 先发送 JSON 消息，让设备显示文字并切到 speaking 状态
            agent_msg = json.dumps({"type": "agent_speak", "text": text, "sentence_id": sentence_id})
            await conn.websocket.send(agent_msg)
            self.logger.bind(tag=TAG).info(f"Agent speak: JSON message sent")

            # 将 TTS 处理放到后台执行，避免阻塞 HTTP 响应
            async def do_tts():
                try:
                    conn.tts.store_tts_text(sentence_id, text)
                    self.logger.bind(tag=TAG).info(f"Agent speak: text stored")
                    conn.tts.tts_text_queue.put(
                        TTSMessageDTO(
                            sentence_id=sentence_id,
                            sentence_type=SentenceType.FIRST,
                            content_type=ContentType.ACTION,
                        )
                    )
                    self.logger.bind(tag=TAG).info(f"Agent speak: FIRST message queued")
                    # 使用 to_thread 避免阻塞事件循环
                    await asyncio.to_thread(
                        conn.tts.tts_one_sentence,
                        conn,
                        ContentType.TEXT,
                        text,
                        None,  # content_file
                        sentence_id,
                    )
                    self.logger.bind(tag=TAG).info(f"Agent speak: tts_one_sentence called")
                    conn.tts.tts_text_queue.put(
                        TTSMessageDTO(
                            sentence_id=sentence_id,
                            sentence_type=SentenceType.LAST,
                            content_type=ContentType.ACTION,
                        )
                    )
                    self.logger.bind(tag=TAG).info(f"Agent speak: LAST message queued")
                except Exception as tts_exc:
                    self.logger.bind(tag=TAG).error(f"Agent speak: TTS failed: {tts_exc}")
                    import traceback
                    self.logger.bind(tag=TAG).error(f"Agent speak: TTS traceback: {traceback.format_exc()}")

            # 创建后台任务执行 TTS
            asyncio.create_task(do_tts())

            response = web.json_response(
                {
                    "code": 200,
                    "msg": "speech queued",
                    "device_id": device_id,
                    "priority": priority,
                    "biz_serial_no": biz_serial_no,
                }
            )
            self._add_cors_headers(response)
            return response
        except Exception as exc:
            self.logger.bind(tag=TAG).error(f"Agent speak failed: {exc}")
            response = web.json_response({"code": 500, "msg": str(exc)})
            self._add_cors_headers(response)
            return response

    async def handle_device_status(self, request):
        try:
            if not self._authorized(request):
                response = web.json_response({"code": 401, "msg": "unauthorized"})
                self._add_cors_headers(response)
                return response

            device_id = (request.match_info.get("device_id") or "").strip()
            if not device_id:
                response = web.json_response(
                    {"code": 400, "msg": "device_id is required", "online": False}
                )
                self._add_cors_headers(response)
                return response
            if self.websocket_server is None:
                response = web.json_response(
                    {
                        "code": 503,
                        "msg": "websocket server is not attached",
                        "device_id": device_id,
                        "online": False,
                        "tts_ready": False,
                    }
                )
                self._add_cors_headers(response)
                return response

            conn = await self.websocket_server.get_active_connection(device_id)
            if conn is None:
                response = web.json_response(
                    {
                        "code": 404,
                        "msg": "device is offline",
                        "device_id": device_id,
                        "online": False,
                        "tts_ready": False,
                    }
                )
                self._add_cors_headers(response)
                return response

            tts_ready = conn.tts is not None
            response = web.json_response(
                {
                    "code": 200 if tts_ready else 409,
                    "msg": "device is online" if tts_ready else "device tts is not ready",
                    "device_id": device_id,
                    "online": True,
                    "tts_ready": tts_ready,
                }
            )
            self._add_cors_headers(response)
            return response
        except Exception as exc:
            self.logger.bind(tag=TAG).error(f"Agent device status failed: {exc}")
            response = web.json_response({"code": 500, "msg": str(exc), "online": False})
            self._add_cors_headers(response)
            return response

    def _authorized(self, request) -> bool:
        token = (
            self.config.get("agent_speak", {}).get("auth_token")
            or self.config.get("agent_speak_auth_token")
            or ""
        )
        if not token:
            return True
        authorization = request.headers.get("Authorization", "")
        if authorization.startswith("Bearer "):
            authorization = authorization[7:]
        return authorization == token
