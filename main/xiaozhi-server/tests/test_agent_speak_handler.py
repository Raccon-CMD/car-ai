import asyncio
import json
import sys
import types
import unittest


try:
    from core.api.agent_speak_handler import AgentSpeakHandler
    from core.providers.tts.dto.dto import ContentType, SentenceType
except ModuleNotFoundError:
    class FakeResponse:
        def __init__(self, *, body=None, status=200, content_type=None):
            self.status = status
            self.headers = {}
            self.body = body or b""
            self.content_type = content_type
            self.text = self.body.decode("utf-8") if isinstance(self.body, bytes) else str(self.body)

    def json_response(data, status=200):
        return FakeResponse(body=json.dumps(data, ensure_ascii=False).encode("utf-8"), status=status)

    fake_web = types.SimpleNamespace(json_response=json_response, Response=FakeResponse)
    fake_aiohttp = types.SimpleNamespace(web=fake_web)
    sys.modules.setdefault("aiohttp", fake_aiohttp)
    sys.modules.setdefault("aiohttp.web", fake_web)

    class FakeLogger:
        def bind(self, **kwargs):
            return self

        def error(self, message):
            self.last_error = message

    fake_logger_module = types.ModuleType("config.logger")
    fake_logger_module.setup_logging = lambda: FakeLogger()
    sys.modules.setdefault("config.logger", fake_logger_module)

    from core.api.agent_speak_handler import AgentSpeakHandler
    from core.providers.tts.dto.dto import ContentType, SentenceType


class FakeRequest:
    def __init__(self, body, headers=None, match_info=None):
        self._body = body
        self.headers = headers or {}
        self.match_info = match_info or {}

    async def json(self):
        return self._body


class FakeWebSocketServer:
    def __init__(self, conn=None):
        self.conn = conn
        self.requested_device_id = None

    async def get_active_connection(self, device_id):
        self.requested_device_id = device_id
        return self.conn


class FakeQueue:
    def __init__(self):
        self.items = []

    def put(self, item):
        self.items.append(item)


class FakeTTS:
    def __init__(self):
        self.tts_text_queue = FakeQueue()
        self.stored = []
        self.sentences = []

    def store_tts_text(self, sentence_id, text):
        self.stored.append((sentence_id, text))

    def tts_one_sentence(self, conn, content_type, content_detail, sentence_id):
        self.sentences.append(
            {
                "conn": conn,
                "content_type": content_type,
                "content_detail": content_detail,
                "sentence_id": sentence_id,
            }
        )


class FakeConnection:
    def __init__(self, tts):
        self.tts = tts
        self.sentence_id = ""
        self.client_abort = True


def response_json(response):
    return json.loads(response.text)


class AgentSpeakHandlerTest(unittest.TestCase):
    def test_rejects_invalid_token_when_auth_token_is_configured(self):
        handler = AgentSpeakHandler({"agent_speak": {"auth_token": "secret"}})
        request = FakeRequest(
            {"device_id": "device-1", "text": "hello"},
            headers={"Authorization": "Bearer wrong"},
        )

        response = asyncio.run(handler.handle_post(request))

        self.assertEqual(response.status, 200)
        self.assertEqual(response_json(response)["code"], 401)

    def test_returns_offline_when_device_connection_is_missing(self):
        handler = AgentSpeakHandler({}, websocket_server=FakeWebSocketServer(conn=None))
        request = FakeRequest({"device_id": "device-1", "text": "hello"})

        response = asyncio.run(handler.handle_post(request))

        body = response_json(response)
        self.assertEqual(body["code"], 404)
        self.assertEqual(body["device_id"], "device-1")

    def test_returns_conflict_when_tts_is_not_ready(self):
        handler = AgentSpeakHandler({}, websocket_server=FakeWebSocketServer(conn=FakeConnection(tts=None)))
        request = FakeRequest({"device_id": "device-1", "text": "hello"})

        response = asyncio.run(handler.handle_post(request))

        body = response_json(response)
        self.assertEqual(body["code"], 409)
        self.assertEqual(body["device_id"], "device-1")

    def test_queues_tts_when_device_is_online(self):
        tts = FakeTTS()
        conn = FakeConnection(tts=tts)
        server = FakeWebSocketServer(conn=conn)
        handler = AgentSpeakHandler({"agent_speak": {"auth_token": "secret"}}, websocket_server=server)
        request = FakeRequest(
            {"device_id": "device-1", "text": "请注意安全", "priority": 2, "biz_serial_no": "biz-1"},
            headers={"Authorization": "Bearer secret"},
        )

        response = asyncio.run(handler.handle_post(request))

        body = response_json(response)
        self.assertEqual(body["code"], 200)
        self.assertEqual(body["msg"], "speech queued")
        self.assertEqual(body["priority"], 2)
        self.assertEqual(body["biz_serial_no"], "biz-1")
        self.assertEqual(server.requested_device_id, "device-1")
        self.assertFalse(conn.client_abort)
        self.assertEqual(tts.stored[0][1], "请注意安全")
        self.assertEqual(tts.sentences[0]["content_type"], ContentType.TEXT)
        self.assertEqual(tts.sentences[0]["content_detail"], "请注意安全")
        self.assertEqual(tts.tts_text_queue.items[0].sentence_type, SentenceType.FIRST)
        self.assertEqual(tts.tts_text_queue.items[-1].sentence_type, SentenceType.LAST)

    def test_device_status_requires_auth_when_configured(self):
        handler = AgentSpeakHandler({"agent_speak": {"auth_token": "secret"}}, websocket_server=FakeWebSocketServer())
        request = FakeRequest({}, headers={"Authorization": "Bearer wrong"}, match_info={"device_id": "device-1"})

        response = asyncio.run(handler.handle_device_status(request))

        self.assertEqual(response_json(response)["code"], 401)

    def test_device_status_returns_offline_when_connection_missing(self):
        handler = AgentSpeakHandler({}, websocket_server=FakeWebSocketServer(conn=None))
        request = FakeRequest({}, match_info={"device_id": "device-1"})

        response = asyncio.run(handler.handle_device_status(request))

        body = response_json(response)
        self.assertEqual(body["code"], 404)
        self.assertFalse(body["online"])
        self.assertFalse(body["tts_ready"])

    def test_device_status_returns_not_ready_when_tts_missing(self):
        handler = AgentSpeakHandler({}, websocket_server=FakeWebSocketServer(conn=FakeConnection(tts=None)))
        request = FakeRequest({}, match_info={"device_id": "device-1"})

        response = asyncio.run(handler.handle_device_status(request))

        body = response_json(response)
        self.assertEqual(body["code"], 409)
        self.assertTrue(body["online"])
        self.assertFalse(body["tts_ready"])

    def test_device_status_returns_online_when_tts_ready(self):
        handler = AgentSpeakHandler({}, websocket_server=FakeWebSocketServer(conn=FakeConnection(tts=FakeTTS())))
        request = FakeRequest({}, match_info={"device_id": "device-1"})

        response = asyncio.run(handler.handle_device_status(request))

        body = response_json(response)
        self.assertEqual(body["code"], 200)
        self.assertTrue(body["online"])
        self.assertTrue(body["tts_ready"])


if __name__ == "__main__":
    unittest.main()
