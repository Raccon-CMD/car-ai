import unittest
import sys
import types


class FakeLogger:
    def bind(self, **kwargs):
        return self

    def debug(self, message):
        self.last_debug = message

    def error(self, message):
        self.last_error = message

    def warning(self, message):
        self.last_warning = message


fake_logger_module = types.ModuleType("config.logger")
fake_logger_module.setup_logging = lambda: FakeLogger()
sys.modules["config.logger"] = fake_logger_module

from plugins_func.functions.escort_agent import (
    escort_confirm_pending_action,
    escort_prepare_task_status_update,
    escort_report_exception,
)


class FakeConnection:
    def __init__(self, escort_config):
        self.config = {"plugins": {"escort_agent": escort_config}}
        self.headers = {}
        self.device_id = "device-1"


class EscortAgentPluginStateToolGuardTest(unittest.TestCase):
    def test_state_tools_are_disabled_when_fastapi_agent_is_primary(self):
        conn = FakeConnection({"force_as_main_model": True})

        response = escort_prepare_task_status_update(conn, target_status="depart")

        self.assertIn("FastAPI Agent 主链路接管", response.response)
        self.assertFalse(hasattr(conn, "_escort_pending_confirmation"))

    def test_state_tool_guard_blocks_pending_confirm_and_exception_report(self):
        conn = FakeConnection({"fastapi_agent_primary": True})
        conn._escort_pending_confirmation = {
            "type": "task_status_update",
            "target_status": "depart",
            "status_label": "出车",
        }

        confirm_response = escort_confirm_pending_action(conn, answer="确认")
        exception_response = escort_report_exception(
            conn,
            exception_type="车辆故障",
            description="无法启动",
        )

        self.assertIn("FastAPI Agent 主链路接管", confirm_response.response)
        self.assertIn("FastAPI Agent 主链路接管", exception_response.response)

    def test_state_tools_can_be_explicitly_enabled_without_fastapi_primary_mode(self):
        conn = FakeConnection({"enable_state_tools": True})

        response = escort_prepare_task_status_update(conn, target_status="depart")

        self.assertIn("是否将当前任务状态更新为", response.response)
        self.assertEqual(conn._escort_pending_confirmation["target_status"], "depart")


if __name__ == "__main__":
    unittest.main()
