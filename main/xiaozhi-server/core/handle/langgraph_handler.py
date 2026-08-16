"""LangGraph 意图处理入口"""

import json
import logging
from config.logger import setup_logging
from core.intent_router import create_intent_router, RouterState
from plugins_func.register import Action, ActionResponse, all_function_registry

TAG = __name__
logger = setup_logging()

# 全局路由图实例（延迟初始化）
_intent_router = None


def _get_router():
    """懒加载路由图"""
    global _intent_router
    if _intent_router is None:
        _intent_router = create_intent_router()
    return _intent_router


async def handle_langgraph_intent(conn, text: str) -> bool:
    """
    LangGraph 意图处理入口。
    返回 True 表示已处理（工具执行完毕），返回 False 表示走常规对话流程。
    """
    logger.bind(tag=TAG).info(f"handle_langgraph_intent 被调用: text='{text}'")
    try:
        router = _get_router()

        # 获取可用工具
        available_tools = {}
        for name, item in all_function_registry.items():
            if isinstance(item, dict):
                available_tools[name] = item.get("description", "")
            else:
                available_tools[name] = item.description if hasattr(item, 'description') else ""

        # 运输系统工具
        transport_tools = [
            "escort_get_current_task",
            "escort_identify_container",
            "escort_emergency_knowledge_query",
            "escort_report_exception",
            "escort_prepare_task_status_update",
            "escort_confirm_pending_action",
        ]

        # 堆场系统工具（示例，实际需根据业务添加）
        yard_tools = [
            "yard_container_location",
            "yard_capacity_query",
            "yard_statistics",
        ]

        # 构建初始状态
        initial_state: RouterState = {
            "user_input": text,
            "system_type": "",
            "tool_name": "",
            "tool_args": {},
            "tool_result": None,
            "response": "",
            "llm_model": conn.llm,
            "available_tools": available_tools,
            "transport_tools": transport_tools,
            "yard_tools": yard_tools,
        }

        logger.bind(tag=TAG).info(f"LangGraph 路由开始: 输入='{text}', LLM类型={type(conn.llm).__name__}")

        # 执行路由图
        result = await router.ainvoke(initial_state)

        logger.bind(tag=TAG).info(
            f"LangGraph 路由完成: 系统={result.get('system_type')}, "
            f"工具={result.get('tool_name')}, "
            f"参数={result.get('tool_args')}"
        )

        tool_name = result.get("tool_name")
        tool_args = result.get("tool_args", {})

        # 如果是 direct_answer，直接回复
        if tool_name == "direct_answer":
            response_text = tool_args.get("response", result.get("response", ""))
            if response_text:
                conn.executor.submit(
                    conn.tts.tts_one_sentence,
                    conn,
                    content_detail=response_text,
                )
                return True

        # 如果有工具调用，执行工具
        if tool_name and tool_name in all_function_registry:
            func_item = all_function_registry[tool_name]
            func = func_item.func if hasattr(func_item, 'func') else None
            if func:
                try:
                    action_response = func(conn, **tool_args)
                    if isinstance(action_response, ActionResponse):
                        if action_response.response:
                            conn.executor.submit(
                                conn.tts.tts_one_sentence,
                                conn,
                                content_detail=action_response.response,
                            )
                        return True
                except Exception as e:
                    logger.bind(tag=TAG).error(f"工具执行失败: {e}")

        return False

    except Exception as e:
        logger.bind(tag=TAG).error(f"LangGraph 意图处理失败: {e}")
        import traceback
        logger.bind(tag=TAG).error(traceback.format_exc())
        return False
