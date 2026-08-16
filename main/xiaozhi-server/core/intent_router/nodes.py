"""LangGraph 路由节点实现"""

import json
import logging
from typing import Literal

from .state import RouterState
from .prompts import CLASSIFY_PROMPT, TRANSPORT_ROUTER_PROMPT, YARD_ROUTER_PROMPT

TAG = __name__
logger = logging.getLogger(__name__)


def _call_llm(state: RouterState, prompt: str) -> str:
    """调用 LLM 获取响应"""
    llm = state.get("llm_model")
    if llm is None:
        logger.warning(f"[{TAG}] LLM 未配置")
        return ""
    try:
        logger.debug(f"[{TAG}] 调用 LLM: 类名={type(llm).__name__}, 模块={type(llm).__module__}")
        return llm.response_no_stream("", prompt)
    except Exception as e:
        logger.error(f"[{TAG}] LLM 调用失败: {e}")
        import traceback
        logger.debug(traceback.format_exc())
        return ""


def classify_intent(state: RouterState) -> RouterState:
    """节点1：判断用户问题属于运输系统、堆场系统还是其他"""
    user_input = state["user_input"]
    prompt = CLASSIFY_PROMPT.format(user_input=user_input)
    result = _call_llm(state, prompt).strip().lower()

    # LLM 失败时，默认走运输系统（押运场景）
    if not result:
        system_type = "transport_system"
        logger.warning(f"[{TAG}] LLM 分类失败，默认走运输系统")
    elif "transport" in result:
        system_type = "transport_system"
    elif "yard" in result:
        system_type = "yard_system"
    else:
        system_type = "other"

    logger.info(f"[{TAG}] 意图分类: '{user_input}' -> {system_type}")
    state["system_type"] = system_type
    return state


def transport_router(state: RouterState) -> RouterState:
    """节点2a：运输系统工具选择"""
    user_input = state["user_input"]
    transport_tools = state.get("transport_tools", [])

    # 构建工具描述
    available_tools = state.get("available_tools", {})
    tool_descs = []
    for name in transport_tools:
        if name in available_tools:
            tool_descs.append(f"- {name}: {available_tools[name]}")
    tool_descriptions = "\n".join(tool_descs) if tool_descs else "无可用工具"

    logger.info(f"[{TAG}] 运输工具列表: {transport_tools}")
    logger.info(f"[{TAG}] 工具描述: {tool_descriptions[:300]}...")

    prompt = TRANSPORT_ROUTER_PROMPT.format(
        user_input=user_input,
        tool_descriptions=tool_descriptions,
    )

    result = _call_llm(state, prompt)
    parsed = _parse_json_result(result)

    state["tool_name"] = parsed.get("tool_name", "direct_answer")
    state["tool_args"] = parsed.get("tool_args", {})
    logger.info(f"[{TAG}] 运输路由: '{user_input}' -> {state['tool_name']}({state['tool_args']})")
    return state


def yard_router(state: RouterState) -> RouterState:
    """节点2b：堆场系统工具选择"""
    user_input = state["user_input"]
    yard_tools = state.get("yard_tools", [])

    # 构建工具描述
    available_tools = state.get("available_tools", {})
    tool_descs = []
    for name in yard_tools:
        if name in available_tools:
            tool_descs.append(f"- {name}: {available_tools[name]}")
    tool_descriptions = "\n".join(tool_descs) if tool_descs else "无可用工具"

    prompt = YARD_ROUTER_PROMPT.format(
        user_input=user_input,
        tool_descriptions=tool_descriptions,
    )

    result = _call_llm(state, prompt)
    parsed = _parse_json_result(result)

    state["tool_name"] = parsed.get("tool_name", "direct_answer")
    state["tool_args"] = parsed.get("tool_args", {})
    logger.info(f"[{TAG}] 堆场路由: '{user_input}' -> {state['tool_name']}({state['tool_args']})")
    return state


def direct_answer_node(state: RouterState) -> RouterState:
    """节点3：直接回答（不调用工具）"""
    user_input = state["user_input"]

    # 让 LLM 直接生成回复
    prompt = f"""用户问题：{user_input}
请用简短、口语化的方式直接回答。不要调用任何工具。"""
    response = _call_llm(state, prompt)

    state["response"] = response or "抱歉，我暂时无法回答这个问题。"
    logger.info(f"[{TAG}] 直接回答: '{user_input}' -> '{state['response'][:50]}'")
    return state


def execute_tool_node(state: RouterState) -> RouterState:
    """节点4：执行选中的工具"""
    # 这个节点实际在 langgraph_handler 中由 func_handler 执行
    # 这里只记录路由结果，实际执行交由现有工具执行机制
    logger.info(f"[{TAG}] 待执行工具: {state['tool_name']}({state['tool_args']})")
    return state


def _parse_json_result(text: str) -> dict:
    """从 LLM 响应中提取 JSON"""
    text = text.strip()
    # 尝试直接解析
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # 尝试提取 ```json ... ``` 块
    import re
    match = re.search(r'```json\s*(.*?)\s*```', text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    # 尝试找第一个 { ... }
    match = re.search(r'\{.*\}', text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass

    logger.warning(f"[{TAG}] 无法解析 JSON: {text[:200]}")
    return {}


def route_decision(state: RouterState) -> Literal["transport_router", "yard_router", "direct_answer_node"]:
    """路由决策函数"""
    system_type = state.get("system_type", "other")
    if system_type == "transport_system":
        return "transport_router"
    elif system_type == "yard_system":
        return "yard_router"
    else:
        return "direct_answer_node"
