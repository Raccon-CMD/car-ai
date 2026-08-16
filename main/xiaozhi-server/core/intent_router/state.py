"""LangGraph 路由状态定义"""

from typing import TypedDict, Optional, Any


class RouterState(TypedDict):
    """意图路由状态"""
    user_input: str                    # 用户原始输入
    system_type: str                   # transport_system / yard_system / other
    tool_name: str                     # 选中的工具名
    tool_args: dict                    # 工具参数
    tool_result: Optional[dict]        # 工具执行结果
    response: str                      # 最终回复内容
    llm_model: Any                     # LLM 实例
    available_tools: dict              # 可用工具描述 {tool_name: tool_desc}
    transport_tools: list              # 运输系统工具名列表
    yard_tools: list                   # 堆场系统工具名列表
